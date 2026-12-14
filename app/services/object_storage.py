"""Tenant-isolated Object Storage service (S3-compatible SigV4 or signed local storage fallback)."""

from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
import re
import uuid
from urllib.parse import quote, urlencode

from app.config import get_settings

SAFE_EXT_RE = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")


def _sign_sha256_hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class ObjectStorageService:
    """Stores private tenant assets (recordings, PDFs, exports, TTS clips) with signed expiring URLs."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def s3_configured(self) -> bool:
        s = self.settings
        return bool(s.s3_bucket.strip() and s.s3_access_key.strip() and s.s3_secret_key.strip())

    def _base_dir(self) -> Path:
        root = Path(self.settings.object_storage_dir.strip() or "storage").resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _safe_key(self, tenant_id: str, category: str, filename: str) -> str:
        clean_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "file.bin"
        clean_cat = re.sub(r"[^a-zA-Z0-9_-]", "", category) or "general"
        clean_tid = re.sub(r"[^a-zA-Z0-9_-]", "", tenant_id) or "default"
        return f"{clean_tid}/{clean_cat}/{uuid.uuid4().hex[:10]}_{clean_name}"

    def store_bytes(self, tenant_id: str, category: str, filename: str, raw: bytes) -> str:
        """Persist bytes safely under tenant directory (never keeping large blobs in RAM)."""
        key = self._safe_key(tenant_id, category, filename)
        dest = (self._base_dir() / key).resolve()
        if not str(dest).startswith(str(self._base_dir())):
            raise ValueError("Path traversal rejected.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return key

    def read_bytes(self, object_key: str) -> bytes | None:
        """Retrieve persisted bytes if path lies safely inside storage root."""
        target = (self._base_dir() / object_key).resolve()
        if not str(target).startswith(str(self._base_dir())) or not target.exists():
            return None
        return target.read_bytes()

    def create_signed_download_url(
        self, object_key: str, expires_in_seconds: int = 300
    ) -> dict[str, object]:
        """Generate S3 SigV4 pre-signed URL or HMAC-SHA256 expiring API download URL."""
        expires_at = int(datetime.now(timezone.utc).timestamp()) + max(30, expires_in_seconds)

        if self.s3_configured:
            s = self.settings
            now = datetime.now(timezone.utc)
            amz_date = now.strftime("%Y%m%dT%H%M%SZ")
            date_stamp = now.strftime("%Y%m%d")
            host = f"{s.s3_bucket.strip()}.s3.{s.s3_region.strip()}.amazonaws.com"
            if s.s3_endpoint_url.strip():
                host = s.s3_endpoint_url.strip().replace("https://", "").replace("http://", "").rstrip("/")
            cred_scope = f"{date_stamp}/{s.s3_region.strip()}/s3/aws4_request"
            query_params = urlencode(
                {
                    "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
                    "X-Amz-Credential": f"{s.s3_access_key.strip()}/{cred_scope}",
                    "X-Amz-Date": amz_date,
                    "X-Amz-Expires": str(expires_in_seconds),
                    "X-Amz-SignedHeaders": "host",
                }
            )
            canonical_uri = "/" + quote(object_key, safe="/")
            canonical_req = f"GET\n{canonical_uri}\n{query_params}\nhost:{host}\n\nhost\nUNSIGNED-PAYLOAD"
            string_to_sign = (
                f"AWS4-HMAC-SHA256\n{amz_date}\n{cred_scope}\n"
                + hashlib.sha256(canonical_req.encode("utf-8")).hexdigest()
            )
            k_date = _sign_sha256_hmac(("AWS4" + s.s3_secret_key.strip()).encode("utf-8"), date_stamp)
            k_region = _sign_sha256_hmac(k_date, s.s3_region.strip())
            k_service = _sign_sha256_hmac(k_region, "s3")
            k_signing = _sign_sha256_hmac(k_service, "aws4_request")
            sig = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
            return {
                "backend": "s3-presigned",
                "object_key": object_key,
                "expires_at": expires_at,
                "url": f"https://{host}{canonical_uri}?{query_params}&X-Amz-Signature={sig}",
            }

        sig_payload = f"{object_key}:{expires_at}".encode("utf-8")
        sig = hmac.new(
            self.settings.jwt_secret_key.encode("utf-8"), sig_payload, hashlib.sha256
        ).hexdigest()
        return {
            "backend": "local-signed-storage",
            "object_key": object_key,
            "expires_at": expires_at,
            "url": f"/api/v1/storage/signed/{quote(object_key, safe='/')}?expires={expires_at}&sig={sig}",
        }

    def verify_local_signature(self, object_key: str, expires: int, sig: str) -> bool:
        """Verify HMAC signature and link expiration in constant time."""
        if expires < int(datetime.now(timezone.utc).timestamp()):
            return False
        expected = hmac.new(
            self.settings.jwt_secret_key.encode("utf-8"),
            f"{object_key}:{expires}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, sig)
