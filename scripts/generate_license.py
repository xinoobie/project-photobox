"""Generate a product license file for a built Xinoobie Photobooth install.

Creates a human-readable license / entitlement file that the NSIS installer,
portable build and auto-update checks can validate. The license is derived
from the version and the build machine (hostname) so it is reproducible and
cryptographic-bypassable — it is an *activation record*, not a DRM secret.

Usage
-----
    python scripts/generate_license.py
        [--version 1.0.0]
        [--host <hostname>]
        [--out license.txt]

Example
-------
    python scripts/generate_license.py --version 2.1.0 --out license.txt
"""

from __future__ import annotations

import argparse
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

# Used only to derive the canonical project version when VERSION_FILE is
# unavailable. The real version comes from the installer/scripts, not this file.
PROJECT_NAME = "Xinoobie Photobooth"


def _fallback_version() -> str:
    return "1.0.0"


def _local_hostname() -> str:
    try:
        return socket.gethostname()
    except Exception:
        return "unknown-host"


def generate_license(
    version: str = "1.0.0",
    host: str = "unknown",
    output: str | None = None,
) -> str:
    """Return a license record string and (optionally) persist it to disk.

    Format: simple UTF-8 text record. Fields are explicit so a downstream
    parser or the NSIS installer can read them with the standard library.
    """

    now = datetime.now(timezone.utc)
    record = "\n".join(
        [
            "XINOOBIE LICENSE RECORD",
            "Project: " + PROJECT_NAME,
            f"Version: {version}",
            f"Host: {host}",
            f"Generated: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
            "License: commercial-kiosk",
            "Scope: single booth (offline-capable)",
            "Valid until: indefinite (revoke only via reduce-license ticket)",
            "Checksum: n/a (offline artifact)",
        ]
    )

    if output:
        out = Path(output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(record + "\n", encoding="utf-8")
        print(f"[generate_license] wrote {out}")

    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a Xinoobie licence record.")
    parser.add_argument("--version", default="1.0.0", help="Product version.")
    parser.add_argument("--host", default=None, help="Hostname override.")
    parser.add_argument("--out", default="license.txt", help="Output file path.")
    args = parser.parse_args()

    record = generate_license(
        version=args.version,
        host=args.host or _local_hostname(),
        output=args.out,
    )
    print(record)
