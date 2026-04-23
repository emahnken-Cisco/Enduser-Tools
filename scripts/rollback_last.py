"""Convenience wrapper: roll back the most recent rename run.

Finds the newest manifest under `output/manifests/` and invokes
`scripts/rename_agents_to_hostname.py --rollback <manifest> --export-csv`.

This is a thin helper intended for the VS Code task
"TE: Rollback last run". Prefer calling the rename script directly with an
explicit manifest path for any non-interactive / automated use.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MANIFEST_DIR = REPO_ROOT / "output" / "manifests"


def _latest_manifest() -> Path:
    if not MANIFEST_DIR.is_dir():
        raise FileNotFoundError(
            f"No manifest directory found at {MANIFEST_DIR}. "
            "Run a rename first, or call rename_agents_to_hostname.py --rollback <path>."
        )
    candidates = sorted(
        (p for p in MANIFEST_DIR.glob("*.json") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for candidate in candidates:
        name = candidate.name
        if "rollback_of_" in name:
            continue
        return candidate
    raise FileNotFoundError(
        f"No rename manifest found under {MANIFEST_DIR}. Nothing to roll back."
    )


def main() -> int:
    try:
        manifest = _latest_manifest()
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if not manifest.is_relative_to(MANIFEST_DIR):
        print(f"Refusing to use manifest outside {MANIFEST_DIR}: {manifest}", file=sys.stderr)
        return 2

    print(f"Rolling back using manifest: {manifest}")
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from rename_agents_to_hostname import main as rename_main  # noqa: E402

    return rename_main(["--rollback", str(manifest), "--export-csv"])


if __name__ == "__main__":
    raise SystemExit(main())
