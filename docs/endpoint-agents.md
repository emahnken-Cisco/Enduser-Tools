# Endpoint Agents

This document explains how `scripts/list_endpoint_agents.py` works and how to
extend the toolkit with additional Endpoint Agent workflows.

## API overview

ThousandEyes exposes Endpoint Agents through its REST API (v7):

- **Base URL:** `https://api.thousandeyes.com/v7`
- **List agents:** `GET /endpoint/agents`
- **Get agent:** `GET /endpoint/agents/{agentId}`
- **Delete agent:** `DELETE /endpoint/agents/{agentId}`
- **Update labels:** `POST /endpoint/agents/{agentId}/labels`

Reference:
<https://developer.cisco.com/docs/thousandeyes/list-endpoint-agents/>

### Authentication

All endpoints require an OAuth Bearer token passed in the `Authorization`
header. Generate a token from *Account Settings → Users and Roles → Profile →
User API Tokens → OAuth Bearer Token*.

```
Authorization: Bearer <token>
Accept: application/json
```

This repository **never hardcodes tokens**. The token is loaded from the
`THOUSANDEYES_BEARER_TOKEN` environment variable (typically via a local `.env`
file, which is git-ignored).

### Common query parameters

| Parameter         | Purpose                                                       |
| ----------------- | ------------------------------------------------------------- |
| `aid`             | Account group ID. Optional when the token has a default group.|
| `agentTypes`      | `endpoint-agent` or `enterprise-agent`.                       |
| `includeDeleted`  | `true` to include deleted agents.                             |
| `expand`          | Comma-separated list of expanded fields (e.g. `clients`).     |
| `max`             | Page size hint (the API enforces its own max).                |
| `cursor`          | Opaque pagination cursor (follow `_links.next.href`).         |

### Pagination

Responses include a `_links.next.href` URL when more pages exist. The client
in `thousandeyes/client.py` follows that link until exhausted, yielding one
agent at a time. A safety limit (`MAX_PAGES_SAFETY_LIMIT`) protects against
runaway pagination loops.

### Rate limits

ThousandEyes returns HTTP `429` with a `Retry-After` header when a client is
throttled. The client raises `ThousandEyesAPIError` with
`status_code=429` in that case. For long-running scripts, wrap the call in a
retry loop using `thousandeyes.client.backoff_sleep`.

## Script: `list_endpoint_agents.py`

### What it does

1. Loads configuration from `.env` via `thousandeyes.config.load_config`.
2. Creates a `ThousandEyesClient` with a bounded HTTP timeout and HTTPS-only
   base URL.
3. Iterates `GET /endpoint/agents`, following pagination links until all
   agents have been returned.
4. Renders output as a table, JSON, or CSV and either prints it to stdout or
   writes it to a file.

### Output fields (table mode)

The table mode highlights the most commonly-useful fields:

- `id` – stable agent identifier (UUID)
- `name` – user-assigned display name
- `computerName` – OS-reported hostname
- `platform` / `osVersion`
- `agentType` – `endpoint-agent` or `enterprise-agent`
- `status` – e.g. `online`, `offline`, `disabled`
- `lastSeen` – ISO 8601 timestamp
- `version` – installed agent version

For full fidelity (all fields the API returns), use `--format json` or
`--format csv`.

### Exit codes

| Code | Meaning                                                         |
| ---- | --------------------------------------------------------------- |
| `0`  | Success.                                                        |
| `2`  | Configuration or API error (details logged to stderr).          |

## Script: `rename_agents_to_hostname.py`

### What it does

1. Loads all Endpoint agents and takes a **before snapshot** (id, name,
   `computerName`, platform, OS version, agent type, status, version,
   `lastSeen`).
2. Builds a plan: for each agent whose `name` differs from its
   `computerName`, it prepares a `PATCH /endpoint/agents/{agentId}` with
   `{ "name": "<hostname>" }`. Agents without a hostname or with a hostname
   longer than 255 characters are skipped with a recorded reason.
3. Prints the plan, asks for confirmation (unless `--yes`), and — when
   `--export-csv` is set or the prompt answers yes — writes the before
   snapshot and plan under `output/snapshots/` and `output/reports/`.
4. Applies changes one at a time with a small inter-call delay (default
   `0.1s`) to stay well inside ThousandEyes rate limits.
5. Writes a **rollback manifest** (`output/manifests/<timestamp>_manifest.json`)
   containing every successful change. Each entry records `agent_id`,
   `previous_name`, `new_name`, and `computer_name`.
6. Re-lists the agents to capture an **after snapshot**, then verifies that
   each API-reported name actually matches the intended hostname. The
   verification report flags any mismatch.

### Rollback flow

Use `--rollback <manifest.json>` to revert the most recent run:

1. The manifest is loaded and validated.
2. If its `aid` differs from the current environment, the script refuses to
   continue without explicit confirmation.
3. The current state is captured as the rollback "before" snapshot.
4. For each manifest entry, if the agent still exists and its current name
   differs from the manifest's `previous_name`, a PATCH restores the prior
   name.
5. An **inverse manifest** is written so the rollback itself can be rolled
   back if needed.
6. After snapshot + verification report follow the same format as the apply
   flow.

### Security controls

- All agent IDs are validated against `^[A-Za-z0-9_-]{1,128}$` before being
  inserted into a URL path — this prevents any form of path traversal or
  injection via malformed IDs returned from upstream.
- Agent names are validated: non-empty, ≤ 255 chars, no control characters.
- The `PATCH` body is constructed from typed fields only (no user strings are
  templated into JSON).
- The client automatically retries `429` and transient `5xx` responses with
  exponential backoff that honors the `Retry-After` header.
- The bearer token is never logged, even at DEBUG; only the URL path and
  status code are logged during retries.
- Outputs are written under the user-supplied `--output-dir` with
  `mkdir(parents=True, exist_ok=True)` + `Path.write_text` — no shell
  redirection is used.

## Extending the toolkit

Typical next steps for an Endpoint Agent operations repo:

- `scripts/get_agent.py` – fetch a single agent (with `expand=clients,labels`).
- `scripts/bulk_delete_offline.py` – delete agents offline for > N days.
- `scripts/apply_labels.py` – bulk-apply labels from a CSV mapping.
- `scripts/export_connection_stats.py` – pull connection test results.

When adding scripts, reuse `ThousandEyesClient` so authentication, pagination,
error handling, and rate-limit behavior stay consistent.

### Guidelines

- Never read or write the bearer token outside of `thousandeyes/config.py`.
  Pass the configured client around instead.
- Never log request/response bodies at `INFO` or above; they can contain
  device identifiers or user information. Use `DEBUG` with care, and redact
  headers if you add any body logging.
- Default to HTTPS and a bounded timeout on every outbound request.
- Validate CLI inputs with `argparse` choices / explicit allow-lists; don't
  pass raw user input as URL path segments.
- Write outputs to files that the caller owns (the script uses
  `Path.mkdir(parents=True, exist_ok=True)` + `Path.write_text`). Avoid
  shelling out to the OS to write files.
