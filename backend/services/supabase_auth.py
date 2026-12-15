"""Supabase JWT verification for real-data mode.

Verifies the access token the frontend sends as ``Authorization: Bearer``
against the project's JWKS (asymmetric keys, current Supabase default).
Legacy projects that still sign with the shared JWT secret are supported
via SUPABASE_JWT_SECRET (HS256). Signature, expiry, audience and issuer
are all checked; anything else raises ValueError and the API returns 401.

Role/org resolution order (see services/auth.py):
1. a row in the ``users`` table (id = Supabase user id) — org + role there win;
2. ``app_metadata.org_id`` / ``app_metadata.role`` claims set by an admin;
3. CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS -> admin of their own workspace;
4. otherwise: viewer in a workspace scoped to their own user id.
"""
from __future__ import annotations

import os

import jwt
from jwt import PyJWKClient

from services import config

_jwks_client: PyJWKClient | None = None
_jwks_url: str | None = None


class SupabaseNotConfiguredError(RuntimeError):
    pass


def _client() -> PyJWKClient:
    global _jwks_client, _jwks_url
    base = config.supabase_url()
    if not base:
        raise SupabaseNotConfiguredError("SUPABASE_URL is not set.")
    url = f"{base}/auth/v1/.well-known/jwks.json"
    if _jwks_client is None or _jwks_url != url:
        _jwks_client = PyJWKClient(url, cache_keys=True, lifespan=3600)
        _jwks_url = url
    return _jwks_client


def verify_supabase_token(token: str) -> dict:
    """Verify a Supabase access token; return its claims. Raises ValueError."""
    if not token:
        raise ValueError("Missing access token.")
    base = config.supabase_url()
    issuer = f"{base}/auth/v1" if base else None
    secret = os.environ.get("SUPABASE_JWT_SECRET")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise ValueError(f"Malformed access token: {exc}") from exc
    try:
        if header.get("alg") == "HS256" and secret:
            claims = jwt.decode(
                token, secret, algorithms=["HS256"],
                audience="authenticated", issuer=issuer,
                options={"require": ["exp", "sub"]},
            )
        elif base:
            signing_key = _client().get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, signing_key.key,
                algorithms=["ES256", "RS256", "EdDSA"],
                audience="authenticated", issuer=issuer,
                options={"require": ["exp", "sub"]},
            )
        else:
            raise SupabaseNotConfiguredError(
                "Set SUPABASE_URL (JWKS) or SUPABASE_JWT_SECRET to verify tokens.")
    except SupabaseNotConfiguredError:
        raise
    except jwt.PyJWTError as exc:
        raise ValueError(f"Invalid access token: {exc}") from exc
    if not claims.get("sub"):
        raise ValueError("Access token has no subject.")
    return claims
