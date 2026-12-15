"""Document storage — Cloudflare R2 design (starter: local metadata only).

Production design (see docs/architecture.md):
- Files are stored in Cloudflare R2 (S3-compatible) under
  ``shipments/<shipment_id>/<evidence_id>-<filename>``.
- Only the storage key, filename, content type, size, and checksum
  are stored in PostgreSQL (``evidence.storage_key``). No file bytes
  live in the database.
- Credentials come ONLY from environment variables
  (``R2_ENDPOINT``, ``R2_ACCESS_KEY_ID``, ``R2_SECRET_ACCESS_KEY``,
  ``R2_BUCKET``). No real credentials are in this repo — ever.

Behaviour: when R2_* env vars are set, files upload to R2 via boto3
(``backend="r2"``) and are read back only through the auth-checked
download endpoint — never a public URL. In demo mode (no DATABASE_URL,
no R2) ``store_file()`` returns metadata only (``backend="local-stub"``).
In real-data mode without R2 configured, uploads are refused rather
than silently losing the file.
"""
import hashlib
import os
from dataclasses import dataclass

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "text/plain",
}
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB


@dataclass
class StoredFile:
    storage_key: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    backend: str = "local-stub"  # "r2" when uploaded to Cloudflare R2


def _r2_client():
    import boto3  # imported lazily so demo mode needs no AWS SDK at runtime
    return boto3.client(
        "s3", endpoint_url=os.environ["R2_ENDPOINT"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto")


def _upload_to_r2(key: str, data: bytes, content_type: str) -> None:
    _r2_client().put_object(Bucket=os.environ["R2_BUCKET"], Key=key,
                            Body=data, ContentType=content_type)


def download_file(storage_key: str) -> tuple[bytes, str]:
    """Fetch evidence bytes from R2. Caller must auth-check first."""
    from services import config
    if not config.r2_configured():
        raise RuntimeError("R2 storage is not configured.")
    obj = _r2_client().get_object(Bucket=os.environ["R2_BUCKET"], Key=storage_key)
    return obj["Body"].read(), obj.get("ContentType") or "application/octet-stream"


def store_file(shipment_id: str, evidence_id: str, filename: str,
               content_type: str, data: bytes) -> StoredFile:
    """Validate and record a file upload. Returns metadata only."""
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ValueError(f"Unsupported file type: {content_type}. "
                         f"Allowed: PDF, JPEG, PNG, WebP, plain text.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"File too large: {len(data)} bytes (max {MAX_FILE_BYTES}).")
    if not filename or "/" in filename or "\\" in filename:
        raise ValueError("Invalid filename.")
    safe_name = filename.replace(" ", "_")
    key = f"shipments/{shipment_id}/{evidence_id}-{safe_name}"
    checksum = hashlib.sha256(data).hexdigest()
    from services import config
    if config.r2_configured():
        _upload_to_r2(key, data, content_type)
        backend = "r2"
    elif config.real_data_mode():
        raise RuntimeError(
            "Real-data mode requires R2 storage: set R2_ENDPOINT / "
            "R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY / R2_BUCKET. "
            "Upload refused rather than losing the file.")
    else:
        backend = "local-stub"
    return StoredFile(storage_key=key, filename=filename, content_type=content_type,
                      size_bytes=len(data), sha256=checksum, backend=backend)
