"""OKF custom check plugin: enforce Neoxone's raw/ and vault/ privacy firewall."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

PRIVATE_DIRS = ("raw", "vault")


def check(context: dict[str, Any]) -> list[dict[str, Any]]:
    repo_root = Path(context["repo_root"])
    findings: list[dict[str, Any]] = []

    # 1. Ensure .gitignore explicitly ignores raw/ and vault/
    gitignore_path = repo_root / ".gitignore"
    if gitignore_path.is_file():
        gi_lines = {line.strip() for line in gitignore_path.read_text(encoding="utf-8").splitlines()}
        for priv in PRIVATE_DIRS:
            if f"{priv}/" not in gi_lines and priv not in gi_lines:
                findings.append(
                    {
                        "severity": "error",
                        "code": "neoxone-privacy-gitignore",
                        "message": f"Private directory '{priv}/' must be listed in .gitignore",
                        "path": ".gitignore",
                    }
                )
    else:
        findings.append(
            {
                "severity": "error",
                "code": "neoxone-privacy-gitignore",
                "message": "Missing .gitignore; private directories raw/ and vault/ must be ignored",
                "path": ".gitignore",
            }
        )

    # 2. Ensure zero files under raw/ or vault/ are tracked or staged in git
    if (repo_root / ".git").exists():
        try:
            proc = subprocess.run(
                ["git", "-C", str(repo_root), "ls-files", "-z", "--", *PRIVATE_DIRS],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode == 0:
                for rel in (p for p in proc.stdout.split("\0") if p):
                    findings.append(
                        {
                            "severity": "error",
                            "code": "neoxone-private-tracked",
                            "message": f"Private source file '{rel}' must NEVER be tracked in git",
                            "path": rel,
                        }
                    )
        except OSError:
            pass

    return findings
