#!/usr/bin/env python3
"""Upload a local image using a Workilot MCP-issued OSS POST policy.

The credential document is read from stdin so signed fields never appear in
process arguments, terminal output, or a persistent temporary file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

MAX_IMAGE_SIZE = 10 * 1024 * 1024
CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
FORM_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
DEFAULT_UPLOAD_HOST_SUFFIX = ".aliyuncs.com"


def _is_allowed_upload_host(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    configured_hosts = {
        value.strip().lower().rstrip(".")
        for value in os.environ.get("WORKILOT_OSS_ALLOWED_HOSTS", "").split(",")
        if value.strip()
    }
    return host.endswith(DEFAULT_UPLOAD_HOST_SUFFIX) or host in configured_hosts


def _curl_quote(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError("upload form value contains a newline")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_curl_config(upload_url: str, form_fields: dict[str, str], image_path: Path) -> str:
    parsed = urlparse(upload_url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("upload URL must use HTTPS and have no embedded credentials")
    if parsed.port not in (None, 443) or not _is_allowed_upload_host(parsed.hostname):
        raise ValueError("upload URL host is not an approved Workilot OSS endpoint")
    if parsed.query or parsed.fragment:
        raise ValueError("upload URL must not contain a query or fragment")

    fields = []
    for name, value in sorted(form_fields.items()):
        if not FORM_NAME.fullmatch(name) or not isinstance(value, str):
            raise ValueError("invalid OSS form field")
        fields.append(f"form-string = {_curl_quote(name + '=' + value)}")

    suffix = image_path.suffix.lower()
    content_type = CONTENT_TYPES.get(suffix)
    if not content_type:
        raise ValueError("only PNG, JPEG, and WebP screenshots are supported")
    form_file = f'file=@{_curl_quote(str(image_path))};type={content_type};filename=screenshot{suffix}'
    fields.append(f"form = {_curl_quote(form_file)}")
    fields.extend(
        [
            "silent",
            "show-error",
            'output = "/dev/null"',
            'write-out = "%{http_code}"',
            "max-time = 120",
            "max-redirs = 0",
            "globoff",
            'proto = "=https"',
        ]
    )
    return "\n".join([f"url = {_curl_quote(upload_url)}", *fields, ""])


def upload(credential: dict[str, object], image_path: Path) -> int:
    upload_url = credential.get("upload_url")
    fields = credential.get("form_fields")
    if not isinstance(upload_url, str) or not isinstance(fields, dict):
        raise ValueError("upload_url and form_fields are required")
    expires_at = credential.get("expires_at")
    if type(expires_at) is not int or expires_at <= time.time():
        raise ValueError("upload credential has expired; request a new credential with the same request_id")

    image_path = image_path.expanduser().resolve(strict=True)
    if not image_path.is_file():
        raise ValueError("screenshot path must be a file")
    size = image_path.stat().st_size
    if size <= 0 or size > MAX_IMAGE_SIZE:
        raise ValueError("screenshot must be between 1 byte and 10 MiB")

    expected_content_type = CONTENT_TYPES.get(image_path.suffix.lower())
    if credential.get("content_type") != expected_content_type:
        raise ValueError("screenshot extension does not match the requested content type")
    if credential.get("size_bytes") != size:
        raise ValueError("screenshot size changed after upload credential was requested")

    with image_path.open("rb") as image_file:
        header = image_file.read(12)
    if not _has_image_signature(image_path.suffix.lower(), header):
        raise ValueError("screenshot content does not match its image extension")

    curl = shutil.which("curl")
    if not curl:
        raise RuntimeError("curl is required to upload the screenshot")
    config = build_curl_config(upload_url, fields, image_path)
    result = subprocess.run(
        [curl, "--disable", "--config", "-"],
        input=config,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "CURL_HOME": os.devnull},
    )
    if result.returncode != 0:
        raise RuntimeError("curl could not complete the OSS upload; retry with the same request_id")
    response = result.stdout.strip()
    if len(response) != 3 or not response.isdigit():
        raise RuntimeError("OSS returned an unreadable upload status")
    status = int(response)
    if status not in (200, 201, 204):
        raise RuntimeError(f"OSS rejected the upload with HTTP {status}")
    return status


def _has_image_signature(suffix: str, header: bytes) -> bool:
    if suffix == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in (".jpg", ".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if suffix == ".webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    return False


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: upload_work_item_attachment.py SCREENSHOT_PATH", file=sys.stderr)
        return 2
    try:
        credential = json.load(sys.stdin)
        if not isinstance(credential, dict):
            raise ValueError("credential input must be a JSON object")
        status = upload(credential, Path(sys.argv[1]))
    except OSError:
        print("could not read the screenshot or run curl", file=sys.stderr)
        return 1
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"OSS upload completed with HTTP {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
