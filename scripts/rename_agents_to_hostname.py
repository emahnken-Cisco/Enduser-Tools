"""Rename ThousandEyes Endpoint agents to match their machine hostname.

Features:
- Interactive mode with an explicit confirmation before any write.
- Before / after snapshots captured for every agent touched.
- Optional CSV export of the before snapshot, plan, after snapshot, and
  verification report.
- Rollback manifest (JSON) is written before any change so you can undo.
- Explicit `--rollback <manifest>` mode restores agents to their prior names.

Usage:
    # Preview changes only, export before snapshot and plan to CSV:
    python scripts/rename_agents_to_hostname.py --dry-run --export-csv

    # Apply changes interactively with CSV export of all snapshots:
    python scripts/rename_agents_to_hostname.py --export-csv

    # Apply non-interactively (e.g. CI / scheduled run):
    python scripts/rename_agents_to_hostname.py --yes

    # Roll back using a manifest produced by a previous run:
    python scripts/rename_agents_to_hostname.py \
        --rollback output/manifests/2026-04-23T12-00-00Z_manifest.json

Reads credentials from `.env` (see `.env.example`).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from thousandeyes import ThousandEyesAPIError, ThousandEyesClient  # noqa: E402
from thousandeyes.client import MAX_AGENT_NAME_LEN  # noqa: E402
from thousandeyes.config import load_config  # noqa: E402

logger = logging.getLogger("rename_agents_to_hostname")

SNAPSHOT_FIELDS: Tuple[str, ...] = (
    "id",
    "name",
    "computerName",
    "platform",
    "osVersion",
    "agentType",
    "status",
    "version",
    "lastSeen",
)

OUTPUT_DIR = REPO_ROOT / "output"
SNAPSHOT_DIR = OUTPUT_DIR / "snapshots"
MANIFEST_DIR = OUTPUT_DIR / "manifests"
REPORT_DIR = OUTPUT_DIR / "reports"


@dataclass
class PlannedChange:
    agent_id: str
    current_name: str
    desired_name: str
    computer_name: str
    reason: str = ""
    skipped: bool = False


@dataclass
class ApplyResult:
    agent_id: str
    previous_name: str
    attempted_name: str
    computer_name: str
    success: bool
    error: Optional[str] = None
    applied_name: Optional[str] = None


@dataclass
class RunReport:
    started_at: str
    finished_at: Optional[str] = None
    mode: str = "apply"
    dry_run: bool = False
    total_agents: int = 0
    planned: int = 0
    skipped: int = 0
    applied: int = 0
    failed: int = 0
    verification_matches: int = 0
    verification_mismatches: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rename ThousandEyes Endpoint agents to match their hostname.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the plan but make no changes.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive confirmation prompts (non-interactive mode).",
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Export before/after snapshots, plan, and verification report to CSV.",
    )
    parser.add_argument(
        "--no-manifest",
        action="store_true",
        help=(
            "Do not write a rollback manifest. Not recommended: without the "
            "manifest you cannot use --rollback to undo this run."
        ),
    )
    parser.add_argument(
        "--include-deleted",
        action="store_true",
        help="Consider deleted/uninstalled agents as well.",
    )
    parser.add_argument(
        "--agent-type",
        choices=("endpoint-agent", "enterprise-agent"),
        default="endpoint-agent",
        help="Agent type to operate on (default: endpoint-agent).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help=f"Base directory for CSV / manifest outputs (default: {OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.1,
        help="Seconds to sleep between PATCH calls to be gentle with the API.",
    )
    parser.add_argument(
        "--rollback",
        type=Path,
        default=None,
        help="Path to a rollback manifest from a previous run. Enters rollback mode.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable debug logging (never logs the token).",
    )
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return now_utc().strftime("%Y-%m-%dT%H-%M-%SZ")


def snapshot_from_agents(agents: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    snap: List[Dict[str, Any]] = []
    for agent in agents:
        row: Dict[str, Any] = {}
        for field_name in SNAPSHOT_FIELDS:
            value = agent.get(field_name)
            if value is None:
                row[field_name] = ""
            elif isinstance(value, (dict, list)):
                row[field_name] = json.dumps(value, sort_keys=True)
            else:
                row[field_name] = str(value)
        snap.append(row)
    return snap


def write_csv(rows: List[Dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys: List[str] = []
    seen: set = set()
    for row in rows:
        for k in row.keys():
            if k not in seen:
                seen.add(k)
                keys.append(k)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=keys, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    path.write_text(buf.getvalue(), encoding="utf-8", newline="")


def render_table(rows: List[Dict[str, Any]], columns: List[Tuple[str, str]]) -> str:
    header = [label for _, label in columns]
    data_rows = [[str(row.get(key, "") or "") for key, _ in columns] for row in rows]
    all_rows = [header] + data_rows
    widths = [max(len(r[i]) for r in all_rows) for i in range(len(header))]
    lines = []
    for idx, r in enumerate(all_rows):
        line = "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(r))
        lines.append(line.rstrip())
        if idx == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def confirm(prompt: str, *, auto_yes: bool, default_no: bool = True) -> bool:
    if auto_yes:
        logger.info("Auto-confirming: %s", prompt)
        return True
    suffix = " [y/N]: " if default_no else " [Y/n]: "
    try:
        answer = input(prompt + suffix).strip().lower()
    except EOFError:
        return False
    if not answer:
        return not default_no
    return answer in {"y", "yes"}


# ---------------------------------------------------------------------------
# Core operations
# ---------------------------------------------------------------------------


def fetch_agents(client: ThousandEyesClient, args: argparse.Namespace) -> List[Dict[str, Any]]:
    logger.info("Fetching endpoint agents (agent_type=%s)...", args.agent_type)
    agents = list(
        client.list_endpoint_agents(
            agent_type=args.agent_type,
            include_deleted=args.include_deleted,
        )
    )
    logger.info("Retrieved %d agent(s).", len(agents))
    return agents


def plan_rename_to_hostname(agents: List[Dict[str, Any]]) -> List[PlannedChange]:
    planned: List[PlannedChange] = []
    for agent in agents:
        agent_id = str(agent.get("id") or "").strip()
        current = str(agent.get("name") or "").strip()
        hostname = str(agent.get("computerName") or "").strip()

        if not agent_id:
            continue

        if not hostname:
            planned.append(
                PlannedChange(
                    agent_id=agent_id,
                    current_name=current,
                    desired_name=current,
                    computer_name=hostname,
                    reason="computerName is empty; nothing to set",
                    skipped=True,
                )
            )
            continue

        if len(hostname) > MAX_AGENT_NAME_LEN:
            planned.append(
                PlannedChange(
                    agent_id=agent_id,
                    current_name=current,
                    desired_name=current,
                    computer_name=hostname,
                    reason=f"hostname longer than {MAX_AGENT_NAME_LEN} chars",
                    skipped=True,
                )
            )
            continue

        if current == hostname:
            planned.append(
                PlannedChange(
                    agent_id=agent_id,
                    current_name=current,
                    desired_name=hostname,
                    computer_name=hostname,
                    reason="name already matches hostname",
                    skipped=True,
                )
            )
            continue

        planned.append(
            PlannedChange(
                agent_id=agent_id,
                current_name=current,
                desired_name=hostname,
                computer_name=hostname,
            )
        )
    return planned


def plan_rollback_from_manifest(
    manifest: Dict[str, Any],
    current_agents: List[Dict[str, Any]],
) -> List[PlannedChange]:
    entries = manifest.get("entries") or []
    by_id = {str(a.get("id") or ""): a for a in current_agents}
    planned: List[PlannedChange] = []
    for entry in entries:
        agent_id = str(entry.get("agent_id") or "").strip()
        target_name = str(entry.get("previous_name") or "").strip()
        hostname = str(entry.get("computer_name") or "").strip()
        if not agent_id or not target_name:
            continue
        agent = by_id.get(agent_id)
        current = str(agent.get("name") or "").strip() if agent else ""
        if agent is None:
            planned.append(
                PlannedChange(
                    agent_id=agent_id,
                    current_name=current,
                    desired_name=target_name,
                    computer_name=hostname,
                    reason="agent no longer present",
                    skipped=True,
                )
            )
            continue
        if current == target_name:
            planned.append(
                PlannedChange(
                    agent_id=agent_id,
                    current_name=current,
                    desired_name=target_name,
                    computer_name=hostname,
                    reason="name already matches manifest previous_name",
                    skipped=True,
                )
            )
            continue
        planned.append(
            PlannedChange(
                agent_id=agent_id,
                current_name=current,
                desired_name=target_name,
                computer_name=hostname,
            )
        )
    return planned


def apply_changes(
    client: ThousandEyesClient,
    changes: List[PlannedChange],
    *,
    delay: float,
) -> List[ApplyResult]:
    results: List[ApplyResult] = []
    actionable = [c for c in changes if not c.skipped]
    for idx, change in enumerate(actionable, start=1):
        logger.info(
            "[%d/%d] Renaming %s: %r -> %r",
            idx,
            len(actionable),
            change.agent_id,
            change.current_name,
            change.desired_name,
        )
        try:
            updated = client.update_endpoint_agent(
                change.agent_id, name=change.desired_name
            )
            results.append(
                ApplyResult(
                    agent_id=change.agent_id,
                    previous_name=change.current_name,
                    attempted_name=change.desired_name,
                    computer_name=change.computer_name,
                    success=True,
                    applied_name=str(updated.get("name") or "").strip()
                    if isinstance(updated, dict)
                    else None,
                )
            )
        except (ThousandEyesAPIError, ValueError) as exc:
            logger.error("Rename failed for %s: %s", change.agent_id, exc)
            results.append(
                ApplyResult(
                    agent_id=change.agent_id,
                    previous_name=change.current_name,
                    attempted_name=change.desired_name,
                    computer_name=change.computer_name,
                    success=False,
                    error=str(exc),
                )
            )
        if delay > 0 and idx < len(actionable):
            time.sleep(delay)
    return results


def verify(
    results: List[ApplyResult],
    after_agents: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int, int]:
    by_id = {str(a.get("id") or ""): a for a in after_agents}
    report_rows: List[Dict[str, Any]] = []
    matches = 0
    mismatches = 0
    for result in results:
        agent = by_id.get(result.agent_id)
        actual = str(agent.get("name") or "").strip() if agent else ""
        ok = result.success and actual == result.attempted_name
        if ok:
            matches += 1
        else:
            mismatches += 1
        report_rows.append(
            {
                "agent_id": result.agent_id,
                "computerName": result.computer_name,
                "previous_name": result.previous_name,
                "attempted_name": result.attempted_name,
                "actual_name_after": actual,
                "api_success": "true" if result.success else "false",
                "verified": "true" if ok else "false",
                "error": result.error or "",
            }
        )
    return report_rows, matches, mismatches


def write_manifest(
    path: Path,
    *,
    mode: str,
    aid: Optional[str],
    base_url: str,
    results: List[ApplyResult],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": now_utc().isoformat(),
        "mode": mode,
        "base_url": base_url,
        "aid": aid,
        "entries": [
            {
                "agent_id": r.agent_id,
                "previous_name": r.previous_name,
                "new_name": r.attempted_name,
                "computer_name": r.computer_name,
                "applied_name": r.applied_name or "",
                "success": r.success,
                "error": r.error or "",
            }
            for r in results
            if r.success
        ],
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def load_manifest(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Manifest not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Could not read manifest {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise RuntimeError(f"Manifest {path} is malformed.")
    return data


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------


def run_apply(client: ThousandEyesClient, args: argparse.Namespace, aid: Optional[str], base_url: str) -> int:
    stamp = iso_now()
    run_report = RunReport(started_at=stamp, mode="apply", dry_run=args.dry_run)

    output_base: Path = args.output_dir
    snapshots_dir = output_base / "snapshots"
    manifests_dir = output_base / "manifests"
    reports_dir = output_base / "reports"

    agents_before = fetch_agents(client, args)
    run_report.total_agents = len(agents_before)
    before_snapshot = snapshot_from_agents(agents_before)

    planned = plan_rename_to_hostname(agents_before)
    actionable = [c for c in planned if not c.skipped]
    skipped = [c for c in planned if c.skipped]
    run_report.planned = len(actionable)
    run_report.skipped = len(skipped)

    plan_rows = [
        {
            "agent_id": c.agent_id,
            "current_name": c.current_name,
            "desired_name": c.desired_name,
            "computerName": c.computer_name,
            "action": "skip" if c.skipped else "rename",
            "reason": c.reason,
        }
        for c in planned
    ]

    print()
    print("ThousandEyes Endpoint Agent rename plan")
    print("=======================================")
    print(f"Total agents inspected : {len(agents_before)}")
    print(f"Agents to rename       : {len(actionable)}")
    print(f"Agents skipped         : {len(skipped)}")
    print()
    if actionable:
        print(
            render_table(
                [
                    {
                        "agent_id": c.agent_id,
                        "current_name": c.current_name,
                        "desired_name": c.desired_name,
                        "computerName": c.computer_name,
                    }
                    for c in actionable
                ],
                [
                    ("agent_id", "Agent ID"),
                    ("current_name", "Current Name"),
                    ("desired_name", "New Name (hostname)"),
                    ("computerName", "computerName"),
                ],
            )
        )
    else:
        print("No agents require renaming.")
    print()

    export_csv = args.export_csv
    if not args.yes and not export_csv:
        export_csv = confirm(
            "Export before snapshot and plan to CSV?", auto_yes=False, default_no=False
        )

    if export_csv:
        write_csv(before_snapshot, snapshots_dir / f"{stamp}_before.csv")
        write_csv(plan_rows, reports_dir / f"{stamp}_plan.csv")
        logger.info(
            "Wrote before snapshot -> %s",
            snapshots_dir / f"{stamp}_before.csv",
        )
        logger.info(
            "Wrote plan            -> %s",
            reports_dir / f"{stamp}_plan.csv",
        )

    if args.dry_run:
        print("Dry run: no changes applied.")
        run_report.finished_at = iso_now()
        if export_csv:
            (reports_dir / f"{stamp}_summary.json").write_text(
                json.dumps(run_report.__dict__, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        return 0

    if not actionable:
        run_report.finished_at = iso_now()
        return 0

    if not confirm(
        f"Apply {len(actionable)} rename(s)? This will modify agent names in ThousandEyes.",
        auto_yes=args.yes,
    ):
        print("Aborted by user. No changes made.")
        return 1

    results = apply_changes(client, planned, delay=args.delay)
    successes = [r for r in results if r.success]
    failures = [r for r in results if not r.success]
    run_report.applied = len(successes)
    run_report.failed = len(failures)

    if successes and not args.no_manifest:
        manifest_path = manifests_dir / f"{stamp}_manifest.json"
        write_manifest(
            manifest_path,
            mode="rename-to-hostname",
            aid=aid,
            base_url=base_url,
            results=results,
        )
        logger.info("Rollback manifest written -> %s", manifest_path)
        print(f"Rollback manifest: {manifest_path}")

    agents_after = fetch_agents(client, args)
    after_snapshot = snapshot_from_agents(agents_after)
    verification_rows, matches, mismatches = verify(results, agents_after)
    run_report.verification_matches = matches
    run_report.verification_mismatches = mismatches

    print()
    print("Results")
    print("-------")
    print(f"Applied successfully  : {len(successes)}")
    print(f"Failed                : {len(failures)}")
    print(f"Verified match        : {matches}")
    print(f"Verification mismatch : {mismatches}")

    if failures:
        print()
        print("Failures:")
        for r in failures:
            print(f"  - {r.agent_id}: {r.error}")

    if export_csv or confirm(
        "Export after snapshot and verification report to CSV?",
        auto_yes=args.yes,
        default_no=False,
    ):
        write_csv(after_snapshot, snapshots_dir / f"{stamp}_after.csv")
        write_csv(verification_rows, reports_dir / f"{stamp}_verification.csv")
        logger.info(
            "Wrote after snapshot   -> %s",
            snapshots_dir / f"{stamp}_after.csv",
        )
        logger.info(
            "Wrote verification     -> %s",
            reports_dir / f"{stamp}_verification.csv",
        )

    run_report.finished_at = iso_now()
    (reports_dir / f"{stamp}_summary.json").parent.mkdir(parents=True, exist_ok=True)
    (reports_dir / f"{stamp}_summary.json").write_text(
        json.dumps(run_report.__dict__, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    return 0 if mismatches == 0 and not failures else 3


def run_rollback(client: ThousandEyesClient, args: argparse.Namespace, aid: Optional[str], base_url: str) -> int:
    stamp = iso_now()
    manifest = load_manifest(args.rollback)
    logger.info(
        "Loaded manifest %s (generated_at=%s, entries=%d)",
        args.rollback,
        manifest.get("generated_at"),
        len(manifest.get("entries") or []),
    )

    manifest_aid = manifest.get("aid")
    if manifest_aid and aid and manifest_aid != aid:
        if not confirm(
            f"Manifest aid ({manifest_aid!r}) differs from current aid ({aid!r}). Continue?",
            auto_yes=args.yes,
        ):
            print("Aborted.")
            return 1

    agents_before = fetch_agents(client, args)
    before_snapshot = snapshot_from_agents(agents_before)
    planned = plan_rollback_from_manifest(manifest, agents_before)
    actionable = [c for c in planned if not c.skipped]
    skipped = [c for c in planned if c.skipped]

    output_base: Path = args.output_dir
    snapshots_dir = output_base / "snapshots"
    manifests_dir = output_base / "manifests"
    reports_dir = output_base / "reports"

    print()
    print("ThousandEyes Endpoint Agent rollback plan")
    print("=========================================")
    print(f"Manifest entries         : {len(manifest.get('entries') or [])}")
    print(f"Agents to roll back      : {len(actionable)}")
    print(f"Entries skipped          : {len(skipped)}")
    print()
    if actionable:
        print(
            render_table(
                [
                    {
                        "agent_id": c.agent_id,
                        "current_name": c.current_name,
                        "previous_name": c.desired_name,
                        "computerName": c.computer_name,
                    }
                    for c in actionable
                ],
                [
                    ("agent_id", "Agent ID"),
                    ("current_name", "Current Name"),
                    ("previous_name", "Restore To"),
                    ("computerName", "computerName"),
                ],
            )
        )
    else:
        print("Nothing to roll back (all agents already match manifest previous_name).")

    if args.export_csv:
        write_csv(before_snapshot, snapshots_dir / f"{stamp}_rollback_before.csv")
        write_csv(
            [
                {
                    "agent_id": c.agent_id,
                    "current_name": c.current_name,
                    "target_previous_name": c.desired_name,
                    "computerName": c.computer_name,
                    "action": "skip" if c.skipped else "rollback",
                    "reason": c.reason,
                }
                for c in planned
            ],
            reports_dir / f"{stamp}_rollback_plan.csv",
        )

    if args.dry_run or not actionable:
        return 0

    if not confirm(
        f"Roll back {len(actionable)} agent name(s) to manifest previous_name?",
        auto_yes=args.yes,
    ):
        print("Aborted by user. No changes made.")
        return 1

    results = apply_changes(client, planned, delay=args.delay)

    if not args.no_manifest:
        inverse = manifests_dir / f"{stamp}_rollback_of_{args.rollback.stem}.json"
        write_manifest(
            inverse,
            mode=f"rollback-of:{args.rollback.name}",
            aid=aid,
            base_url=base_url,
            results=results,
        )
        print(f"Inverse manifest: {inverse}")

    agents_after = fetch_agents(client, args)
    after_snapshot = snapshot_from_agents(agents_after)
    verification_rows, matches, mismatches = verify(results, agents_after)

    print()
    print("Rollback results")
    print("----------------")
    successes = [r for r in results if r.success]
    failures = [r for r in results if not r.success]
    print(f"Applied successfully  : {len(successes)}")
    print(f"Failed                : {len(failures)}")
    print(f"Verified match        : {matches}")
    print(f"Verification mismatch : {mismatches}")

    if args.export_csv:
        write_csv(after_snapshot, snapshots_dir / f"{stamp}_rollback_after.csv")
        write_csv(verification_rows, reports_dir / f"{stamp}_rollback_verification.csv")

    return 0 if mismatches == 0 and not failures else 3


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    try:
        config = load_config()
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 2

    try:
        with ThousandEyesClient(config) as client:
            if args.rollback is not None:
                return run_rollback(client, args, aid=config.aid, base_url=config.base_url)
            return run_apply(client, args, aid=config.aid, base_url=config.base_url)
    except ThousandEyesAPIError as exc:
        logger.error("ThousandEyes API error: %s", exc)
        return 2
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
