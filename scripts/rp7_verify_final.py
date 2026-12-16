#!/usr/bin/env python3
"""RP-7 read-only regression verification for D3.2.
Runs required test groups and two fresh full-suite processes.
No source, schema, migration, config, provider, webhook, lifecycle,
policy, claim, entitlement, dispatch, or endpoint code is modified.
"""

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(r"D:/PERCODINGAN AI/Xinoobie-Photobooth")
PY = REPO / "venv2/Scripts/python.exe"
LOG = REPO / "scripts" / "rp7_verify_final.log"


def run(cmd, log_name):
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {log_name} =====\n")
        start = time.time()
        proc = subprocess.run(
            [str(PY), "-m", "pytest"] + cmd + ["-q", "-p", "no:cacheprovider"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        elapsed = time.time() - start
        fh.write(proc.stdout)
        fh.write(f"\n[{log_name}] EXIT={proc.returncode} ELAPSED={elapsed:.3f}s\n")
    tail = proc.stdout.strip().splitlines()
    return proc.returncode, tail[-3:] if tail else ["(no output)"]


def main():
    groups = [
        ("RP1", ["tests/test_d32_provider_identity.py", "tests/test_d32_provider_id_migration.py"]),
        ("RP2", ["tests/test_d32_reconciliation_policy.py", "tests/test_d32_provider_state.py"]),
        ("RP3", ["tests/test_d32_reconciliation.py"]),
        ("RP4", ["tests/test_d32_reconciliation_service.py"]),
        ("RP4A", ["tests/test_d32_lifecycle_commit_contract.py"]),
        ("RP5", ["tests/test_d32_reconciliation_trigger.py"]),
        ("RP6", ["tests/test_d32_concurrency.py"]),
        ("D31", ["tests/test_d3_webhook_business_validation.py", "tests/test_d31_idempotency_scenarios.py", "tests/test_d31_migration.py"]),
        ("API", ["tests/test_payment_api.py"]),
        ("LIFECYCLE", ["tests/test_payment_closed_terminal_lifecycle.py", "tests/test_payment_expired_lifecycle.py"]),
    ]
    codes = {}
    for name, cmd in groups:
        code, _ = run(cmd, f"GROUP_{name}")
        codes[name] = code

    full_logs = []
    for i, label in enumerate(("first", "second"), start=1):
        code, tail = run(["tests/"], f"FULL_{i}")
        full_logs.append((label, code, tail))

    print("\nRP-7 REGRESSION SUMMARY")
    for name, code in codes.items():
        print(f"{name.upper()}_EXIT={code}")
    for label, code, tail in full_logs:
        print(f"FULL_{label.upper()}_EXIT={code}")
        for line in tail:
            print("  " + line.strip())

    all_ok = all(c == 0 for c in codes.values()) and all(c == 0 for _, c, _ in full_logs)
    print(f"\nPIPELINE_OK={1 if all_ok else 0}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
