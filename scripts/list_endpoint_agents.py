"""List all ThousandEyes Endpoint agents in the configured account group.

Usage:
    python scripts/list_endpoint_agents.py [--format table|json|csv]
                                           [--output PATH]
                                           [--agent-type endpoint-agent|enterprise-agent]
                                           [--include-deleted]

Reads credentials from `.env` (see `.env.example`).
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from pathlib import Path
from typing import Any, Iterable, List, Optional

# Make the repo root importable when invoked as a script.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from thousandeyes import ThousandEyesAPIError, ThousandEyesClient  # noqa: E402
from thousandeyes.config import load_config  # noqa: E402

logger = logging.getLogger("list_endpoint_agents")

TABLE_COLUMNS = [
    ("id", "ID"),
    ("name", "Name"),
    ("computerName", "Computer"),
    ("platform", "Platform"),
    ("osVersion", "OS Version"),
    ("agentType", "Type"),
    ("status", "Status"),
    ("lastSeen", "Last Seen"),
    ("version", "Version"),
]


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pull all ThousandEyes Endpoint agents."
    )
    parser.add_argument(
        "--format",
        choices=("table", "json", "csv"),
        default="table",
        help="Output format (default: table).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file to write output to. Defaults to stdout.",
    )
    parser.add_argument(
        "--agent-type",
        choices=("endpoint-agent", "enterprise-agent"),
        default=None,
        help="Filter by agent type.",
    )
    parser.add_argument(
        "--include-deleted",
        action="store_true",
        help="Include deleted/uninstalled agents in the result.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging.",
    )
    return parser.parse_args(argv)


def fetch_agents(args: argparse.Namespace) -> List[dict]:
    config = load_config()
    with ThousandEyesClient(config) as client:
        return list(
            client.list_endpoint_agents(
                agent_type=args.agent_type,
                include_deleted=args.include_deleted,
            )
        )


def _cell(agent: dict, key: str) -> str:
    value = agent.get(key)
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    return str(value)


def render_table(agents: Iterable[dict]) -> str:
    rows = [[label for _, label in TABLE_COLUMNS]]
    for agent in agents:
        rows.append([_cell(agent, key) for key, _ in TABLE_COLUMNS])

    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for idx, row in enumerate(rows):
        line = "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row))
        lines.append(line.rstrip())
        if idx == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def render_csv(agents: List[dict]) -> str:
    if not agents:
        return ""
    keys: List[str] = []
    seen = set()
    for agent in agents:
        for key in agent.keys():
            if key not in seen:
                seen.add(key)
                keys.append(key)

    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=keys, extrasaction="ignore")
    writer.writeheader()
    for agent in agents:
        writer.writerow(
            {
                k: (
                    json.dumps(v, sort_keys=True)
                    if isinstance(v, (dict, list))
                    else ("" if v is None else v)
                )
                for k, v in agent.items()
            }
        )
    return buf.getvalue()


def render(agents: List[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(agents, indent=2, sort_keys=True)
    if fmt == "csv":
        return render_csv(agents)
    return render_table(agents)


def write_output(content: str, output: Optional[Path]) -> None:
    if output is None:
        sys.stdout.write(content)
        if not content.endswith("\n"):
            sys.stdout.write("\n")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    try:
        agents = fetch_agents(args)
    except ThousandEyesAPIError as exc:
        logger.error("ThousandEyes API error: %s", exc)
        return 2
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 2

    logger.info("Retrieved %d endpoint agent(s).", len(agents))
    rendered = render(agents, args.format)
    write_output(rendered, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
