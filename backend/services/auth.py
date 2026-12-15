"""Authentication + role enforcement.

Two modes:

- Demo mode (no DATABASE_URL): the ``X-ClaimKit-Role`` header selects a
  role for the labelled sample data, exactly as the public demo has
  always worked. This is NOT authentication and only ever touches
  sample rows.
- Real-data mode (DATABASE_URL set): a verified Supabase JWT is
  required on every endpoint. The header grants nothing. If Supabase
  auth is not configured, endpoints fail closed with 503. The resolved
  principal carries the organization id used to scope every query.
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Header, HTTPException
from sqlalchemy import select

from models.roles import Role
from services import config


@dataclass(frozen=True)
class Principal:
    user_id: str
    email: str | None
    role: Role
    org_id: str

    @property
    def actor(self) -> str:
        return self.email or self.user_id


def parse_role(raw: str | None) -> Role:
    if raw is None:
        return Role.VIEWER
    try:
        return Role(raw.strip().lower())
    except ValueError:
        return Role.VIEWER


def check_role(role: Role, allowed: tuple[Role, ...]) -> None:
    if role not in allowed:
        raise PermissionError(
            f"Role '{role.value}' may not perform this action. "
            f"Allowed: {', '.join(r.value for r in allowed)}."
        )


def _resolve_principal(claims: dict) -> Principal:
    from services import db

    user_id = str(claims["sub"])
    email = (claims.get("email") or "").lower() or None
    app_meta = claims.get("app_metadata") or {}

    with db.connection() as conn:
        row = conn.execute(
            select(db.users).where(db.users.c.id == user_id)).mappings().first()
        if row is not None:
            return Principal(user_id=user_id, email=email or row["email"],
                             role=parse_role(row["role"]), org_id=row["org_id"])
        org_id = str(app_meta.get("org_id") or user_id)
        if email and email in config.bootstrap_admin_emails():
            role = Role.ADMIN
        elif app_meta.get("role"):
            role = parse_role(str(app_meta["role"]))
        else:
            role = Role.VIEWER
        conn.execute(db.users.insert().values(
            id=user_id, email=email or f"{user_id}@users.claimkit.invalid",
            role=role.value, org_id=org_id))
        return Principal(user_id=user_id, email=email, role=role, org_id=org_id)


def get_principal(
    authorization: str | None = Header(default=None),
    x_claimkit_role: str | None = Header(default=None),
) -> Principal:
    if not config.real_data_mode():
        role = parse_role(x_claimkit_role)
        return Principal(user_id="demo", email=None, role=role, org_id="demo")
    if not config.auth_configured():
        raise HTTPException(
            status_code=503,
            detail="Real-data mode is on (DATABASE_URL set) but Supabase auth "
                   "is not configured. Set SUPABASE_URL. Refusing requests "
                   "rather than falling back to demo access.")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401,
                            detail="Sign-in required: send a Supabase access token.")
    from services.supabase_auth import SupabaseNotConfiguredError, verify_supabase_token

    try:
        claims = verify_supabase_token(authorization[7:].strip())
    except SupabaseNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return _resolve_principal(claims)


def require_roles(*allowed: Role):
    """FastAPI dependency factory: principal whose role is allowed, else 403."""
    from fastapi import Depends

    def _require(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=403,
                detail=(f"Role '{principal.role.value}' may not perform this action. "
                        f"Allowed: {', '.join(r.value for r in allowed)}."))
        return principal

    return _require


def get_current_role(x_claimkit_role: str | None = Header(default=None)) -> Role:
    """Demo-mode helper kept for compatibility; never used for real data."""
    return parse_role(x_claimkit_role)
