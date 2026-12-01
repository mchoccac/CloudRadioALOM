"""
Cloud Backup Service (S3 / MinIO compatible via SigV4 + httpx.AsyncClient).
Activated when S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY are set.
"""

import datetime
import hashlib
import hmac
import logging
import os
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def get_s3_config() -> Dict[str, str]:
    return {
        "endpoint": os.getenv("S3_ENDPOINT", "").strip().rstrip("/"),
        "bucket": os.getenv("S3_BUCKET", "").strip(),
        "access_key": os.getenv("S3_ACCESS_KEY", "").strip(),
        "secret_key": os.getenv("S3_SECRET_KEY", "").strip(),
        "region": os.getenv("S3_REGION", "us-east-1").strip(),
    }


def is_s3_configured() -> bool:
    cfg = get_s3_config()
    return all([cfg["endpoint"], cfg["bucket"], cfg["access_key"], cfg["secret_key"]])


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(method: str, url: str, payload: bytes, cfg: Dict[str, str]) -> Dict[str, str]:
    parsed = urlparse(url)
    now = datetime.datetime.utcnow()
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    canonical_headers = (
        f"host:{parsed.netloc}\n"
        f"x-amz-content-sha256:{payload_hash}\n"
        f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = (
        f"{method}\n{parsed.path}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
    )
    credential_scope = f"{date_stamp}/{cfg['region']}/s3/aws4_request"
    string_to_sign = (
        f"AWS4-HMAC-SHA256\n{amz_date}\n{credential_scope}\n"
        f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
    )
    k_date = _sign(("AWS4" + cfg["secret_key"]).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, cfg["region"])
    k_service = _sign(k_region, "s3")
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth = (
        f"AWS4-HMAC-SHA256 Credential={cfg['access_key']}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": auth,
    }


async def upload_file_to_s3(filepath: Path, object_key: str) -> bool:
    """Upload a single file to S3/MinIO using AWS SigV4."""
    cfg = get_s3_config()
    if not all([cfg["endpoint"], cfg["bucket"], cfg["access_key"], cfg["secret_key"]]):
        return False

    data = filepath.read_bytes()
    url = f"{cfg['endpoint']}/{cfg['bucket']}/{object_key.lstrip('/')}"
    headers = _sigv4_headers("PUT", url, data, cfg)
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.put(url, content=data, headers=headers)
        return resp.status_code < 400


async def sync_archive_to_s3() -> Dict[str, Any]:
    """Upload archive recordings to S3/MinIO if configured."""
    if not is_s3_configured():
        return {"configured": False, "uploaded": 0, "files": [], "message": "S3 not configured"}

    archive_dir = Path(settings.archive_dir)
    if not archive_dir.exists():
        return {"configured": True, "uploaded": 0, "files": [], "message": "Archive directory empty"}

    uploaded: List[str] = []
    for f in sorted(archive_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in {".mp3", ".aac", ".ogg", ".wav"}:
            ok = await upload_file_to_s3(f, f"archive/{f.name}")
            if ok:
                uploaded.append(f.name)

    return {"configured": True, "uploaded": len(uploaded), "files": uploaded}
