"""Runtime mode configuration.

Demo mode (default): no DATABASE_URL -> in-memory labelled sample data,
exactly as the public demo has always behaved.

Real-data mode: DATABASE_URL set -> PostgreSQL persistence, Supabase JWT
auth required, per-organization scoping. If auth is not configured in
real-data mode the API fails closed (503) instead of falling back to the
demo role header.
"""
import os


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def real_data_mode() -> bool:
    return database_url() is not None


def supabase_url() -> str | None:
    url = os.environ.get("SUPABASE_URL") or None
    return url.rstrip("/") if url else None


def auth_configured() -> bool:
    return bool(supabase_url() or os.environ.get("SUPABASE_JWT_SECRET"))


def bootstrap_admin_emails() -> set[str]:
    raw = os.environ.get("CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def r2_configured() -> bool:
    return all(os.environ.get(k) for k in
               ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"))
