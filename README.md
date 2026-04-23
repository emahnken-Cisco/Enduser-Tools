# Enduser-Tools: ThousandEyes Endpoint Agents

Python tooling for working with **ThousandEyes Endpoint Agents**. This
repository is intended to grow into a collection of operational scripts
(inventory, reporting, label management, etc.), all sharing a small, secure
API client.

The first utility, `scripts/list_endpoint_agents.py`, pulls every Endpoint
Agent visible to your account group and prints it as a table, JSON, or CSV.

---

## Repository layout

```
Enduser-Tools/
├── .env.example                  # Template for local secrets (never commit .env)
├── .gitignore
├── requirements.txt
├── README.md
├── docs/
│   └── endpoint-agents.md        # Detailed script + API notes
├── Makefile                       # Convenience targets (Linux / macOS)
├── .vscode/
│   └── tasks.json                 # One-click VS Code tasks
├── scripts/
│   ├── list_endpoint_agents.py          # Pulls all Endpoint agents
│   ├── rename_agents_to_hostname.py     # Renames agents to match hostname
│   └── rollback_last.py                 # Rolls back using the newest manifest
└── thousandeyes/
    ├── __init__.py
    ├── client.py                 # Minimal REST client (auth, pagination, errors)
    └── config.py                 # Loads config from .env / environment
```

## Prerequisites

- Python 3.10+
- A ThousandEyes account with permission to view Endpoint Agents
- A ThousandEyes API credential. This repo supports two token models:
  - **OAuth Bearer token** (recommended for the core ThousandEyes REST API,
    including `/endpoint/agents`) — generated per user.
  - **Connected Devices API token** (for the Connected Devices APIs: Data,
    Metadata, Instant Test, Test Schedule Move) — generated per organization.

## Getting your ThousandEyes API token

### Option 1 — OAuth Bearer token (core ThousandEyes API)

Use this for the Endpoint Agents script in this repo
(`scripts/list_endpoint_agents.py`), which calls `GET /endpoint/agents` on
`https://api.thousandeyes.com/v7`.

1. Sign in to the ThousandEyes app: <https://app.thousandeyes.com>.
2. Go to **Account Settings → Users and Roles → Profile**.
3. Scroll to **User API Tokens** and click **Create** next to
   **OAuth Bearer Token**.
4. Copy the token immediately. ThousandEyes will not show it again — if you
   lose it, delete it and generate a new one.
5. Paste it into `.env` as `THOUSANDEYES_BEARER_TOKEN=...`.

Reference:
<https://developer.cisco.com/docs/thousandeyes/authentication/>

### Option 2 — Connected Devices API token (per-organization)

Use this only if you are working with the **Connected Devices** product
(Data, Metadata, Instant Test, or Test Schedule Move APIs). Unlike OAuth
Bearer tokens, these are shared across the whole organization, and each API
has its own token list.

1. In the ThousandEyes app, go to
   **Connected Devices → Settings → Your APIs**.
2. Locate the API you need (Data, Metadata, Instant Test, or Test Schedule
   Move). Each row shows a description, endpoint, and token list.
3. Click **Generate Token** (or **Add Token** if tokens already exist).
4. Enter a unique, meaningful name (for example,
   `enduser-tools-<your-team>`) and click **Generate Token**.
5. **Copy the token now.** Connected Devices tokens are obfuscated after the
   popup is closed and cannot be retrieved again. Store it in a secrets
   manager (not in source, email, chat, or shared docs).
6. Paste it into `.env` using a descriptive variable name, for example:

   ```ini
   THOUSANDEYES_CONNECTED_DEVICES_DATA_TOKEN=...
   ```

You can maintain multiple tokens per API (per team, per use case) to enable
rotation without a global outage. Use **Regenerate** to rotate a token in
place, or **Delete** to revoke it; both invalidate any stored copy.

Reference:
<https://docs.thousandeyes.com/product-documentation/connected-devices/usage-guides/accessing-your-apis>

### Token handling rules (apply to all token types)

- Treat every token like a password. Never commit it, log it, paste it into
  chat, or check it into a screenshot.
- Store tokens only in `.env` (git-ignored) or a vault / secrets manager.
- Rotate tokens on a schedule and immediately if exposure is suspected.
- Use the least-privileged account that satisfies the script's needs.

## Setup

Pick the guide that matches your operating system. Each one walks you from
"folder just opened in VS Code" to "first script runs successfully."

- [Windows (PowerShell, step-by-step)](#windows-powershell-step-by-step)
- [macOS (zsh / bash)](#macos-zsh--bash)
- [Linux (bash)](#linux-bash)
- [Run with VS Code tasks (one click)](#run-with-vs-code-tasks-one-click)
- [Run with `make` (Linux / macOS)](#run-with-make-linux--macos)

---

### Windows (PowerShell, step-by-step)

This section assumes you have just opened the `Enduser-Tools` folder in
Visual Studio Code and have **never run a Python script before**. If you
already know Python, skip to the [Usage](#usage) section.

### 0. Install Python 3.10 or newer (one-time)

1. Download the latest Python 3 installer from
   <https://www.python.org/downloads/windows/>.
2. On the first installer screen, tick **"Add python.exe to PATH"**, then
   click **Install Now**.
3. Close and reopen VS Code so it picks up the new PATH.
4. Verify in a PowerShell terminal:

   ```powershell
   python --version
   ```

   You should see `Python 3.10.x` or newer.

### 1. Open a terminal in VS Code

From the menu: **Terminal → New Terminal** (or press
<kbd>Ctrl</kbd>+<kbd>`</kbd>). A PowerShell prompt opens at the repo root.
Confirm the location:

```powershell
Get-Location
```

You should see a path ending in `...\Project\Enduser-Tools`. If not:

```powershell
cd "C:\Users\<you>\OneDrive - Cisco\Documents\Project\Enduser-Tools"
```

### 2. Create and activate a virtual environment

A **virtual environment** (`venv`) keeps this project's Python packages
isolated from the rest of your machine. Run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Your prompt should now start with `(.venv)`.

If activation fails with
`... running scripts is disabled on this system ...`, allow local signed
scripts **once** for your Windows user, then retry the `Activate.ps1`
command above:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

### 3. Tell VS Code to use this virtual environment

1. Press <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> to open the Command
   Palette.
2. Type **Python: Select Interpreter** and press <kbd>Enter</kbd>.
3. Pick the entry pointing at `.\.venv\Scripts\python.exe`.

After this, every new terminal VS Code opens will auto-activate `.venv`.

### 4. Install the Python dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

This installs `requests` and `python-dotenv` into `.venv` only.

### 5. Create your `.env` and add your token

```powershell
Copy-Item .env.example .env
notepad .env
```

In Notepad, set at minimum:

```ini
THOUSANDEYES_BEARER_TOKEN=<paste your OAuth Bearer token here>
```

Optionally set `THOUSANDEYES_AID=<accountGroupId>` to target a specific
account group. Save and close Notepad.

If you have not generated a token yet, see
[Getting your ThousandEyes API token](#getting-your-thousandeyes-api-token).

> **Security:** `.env` is listed in `.gitignore`. Never commit it, paste the
> token on the command line, log it, or share it in chat / screenshots. If a
> token leaks, revoke it from the ThousandEyes UI immediately.

### 6. First run — a safe, read-only check

Always start with the read-only script to confirm your setup before doing
anything that changes data:

```powershell
python scripts\list_endpoint_agents.py
```

A successful run prints a table of your Endpoint agents. A common failure
message such as `THOUSANDEYES_BEARER_TOKEN is not set` means step 5 wasn't
saved; a `401`/`403` from the API means the token is wrong or lacks
permissions.

When that works, continue to the [Usage](#usage) section below.

---

### macOS (zsh / bash)

1. **Install Python 3.10+** (one-time). The easiest options:

   ```bash
   # Homebrew (recommended)
   brew install python@3.12

   # Or install the official installer from https://www.python.org/downloads/macos/
   ```

   Verify in the VS Code terminal (**Terminal → New Terminal**):

   ```bash
   python3 --version
   ```

2. **Confirm you are in the repo root** (path ends in `.../Enduser-Tools`):

   ```bash
   pwd
   ```

3. **Create and activate a virtual environment**:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Your prompt should now start with `(.venv)`.

4. **Select the interpreter in VS Code**: press
   <kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> → **Python: Select
   Interpreter** → choose `.venv/bin/python`.

5. **Install dependencies**:

   ```bash
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

6. **Create your `.env`**:

   ```bash
   cp .env.example .env
   open -a TextEdit .env     # or: nano .env
   ```

   Set `THOUSANDEYES_BEARER_TOKEN=...` and save.

7. **First run** (read-only):

   ```bash
   python scripts/list_endpoint_agents.py
   ```

---

### Linux (bash)

1. **Install Python 3.10+ and venv support** (one-time). For Debian /
   Ubuntu:

   ```bash
   sudo apt update
   sudo apt install -y python3 python3-venv python3-pip
   ```

   For Fedora / RHEL:

   ```bash
   sudo dnf install -y python3 python3-pip
   ```

   Verify:

   ```bash
   python3 --version
   ```

2. **Open a terminal in VS Code** (**Terminal → New Terminal**) and
   confirm the path ends in `.../Enduser-Tools`:

   ```bash
   pwd
   ```

3. **Create and activate a virtual environment**:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Your prompt should now start with `(.venv)`.

4. **Select the interpreter in VS Code**: press
   <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> → **Python: Select
   Interpreter** → choose `.venv/bin/python`.

5. **Install dependencies**:

   ```bash
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

6. **Create your `.env`**:

   ```bash
   cp .env.example .env
   nano .env
   ```

   Set `THOUSANDEYES_BEARER_TOKEN=...` and save.

7. **First run** (read-only):

   ```bash
   python scripts/list_endpoint_agents.py
   ```

---

### Run with VS Code tasks (one click)

A shared task configuration lives at `.vscode/tasks.json`. After selecting
the `.venv` interpreter (step 3 of any setup above), you can run any of
these without typing a command:

1. Press <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd>
   (<kbd>Cmd</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> on macOS).
2. Type **Tasks: Run Task** and press <kbd>Enter</kbd>.
3. Pick the task you want:

   | Task label                                     | What it does                                                     |
   | ---------------------------------------------- | ---------------------------------------------------------------- |
   | `TE: Install dependencies`                     | `pip install -r requirements.txt` into `.venv`.                  |
   | `TE: List endpoint agents (table)`             | Read-only. Prints all endpoint agents as a table.                |
   | `TE: List endpoint agents (CSV -> output/)`    | Writes `output/agents.csv`.                                      |
   | `TE: Rename to hostname (DRY RUN)`             | Previews the rename plan and exports it to CSV.                  |
   | `TE: Rename to hostname (APPLY - interactive)` | Interactive rename with confirmation + rollback manifest.        |
   | `TE: Rollback last run`                        | Rolls back using the newest manifest in `output/manifests/`.     |

All tasks use the interpreter you picked via **Python: Select Interpreter**
(`${command:python.interpreterPath}`), so they work identically on Windows,
macOS, and Linux.

---

### Run with `make` (Linux / macOS)

A `Makefile` is provided for shell users. Common targets:

```bash
make setup           # create .venv and install dependencies
make list            # read-only list of endpoint agents
make list-csv        # export agents to output/agents.csv
make rename-dry      # preview the rename-to-hostname plan (no writes)
make rename          # interactive rename (prompts before any change)
make rollback-last   # roll back using the newest manifest
make clean-output    # delete local output/ (snapshots, reports, manifests)
make clean-venv      # delete the virtual environment
```

`make` is not installed by default on Windows. On Windows, prefer the
PowerShell steps above or the VS Code tasks.

## Usage

Pull all Endpoint agents as a table:

```powershell
python scripts\list_endpoint_agents.py
```

Export as JSON to a file:

```powershell
python scripts\list_endpoint_agents.py --format json --output output\agents.json
```

Export as CSV, including deleted agents, filtered to the Endpoint product:

```powershell
python scripts\list_endpoint_agents.py `
    --format csv `
    --agent-type endpoint-agent `
    --include-deleted `
    --output output\agents.csv
```

### Command reference

| Flag                 | Description                                                        |
| -------------------- | ------------------------------------------------------------------ |
| `--format`           | `table` (default), `json`, or `csv`.                               |
| `--output PATH`      | Write to a file instead of stdout.                                 |
| `--agent-type TYPE`  | Filter to `endpoint-agent` or `enterprise-agent`.                  |
| `--include-deleted`  | Include agents that have been deleted/uninstalled.                 |
| `--verbose`, `-v`    | Enable debug logging (does **not** log the token).                 |

## Rename agents to hostname (`rename_agents_to_hostname.py`)

Interactive script that sets each Endpoint agent's **Name** to its
**`computerName`** (OS hostname), with a full before/after audit trail and an
explicit rollback path.

### What it does

1. Lists all Endpoint agents and takes a **before snapshot**.
2. Computes a plan (`rename` vs. `skip`) and displays it as a table.
3. Optionally exports the before snapshot + plan to CSV.
4. Prompts for confirmation (skip with `--yes` in non-interactive runs).
5. `PATCH`es each agent's name via `/endpoint/agents/{agentId}`.
6. Writes a **rollback manifest** (JSON) listing every successful change.
7. Re-fetches the agents, takes an **after snapshot**, and runs verification
   (checks that the API-reported name actually matches the hostname).
8. Optionally exports the after snapshot + verification report to CSV.

### Usage

Preview only, export before snapshot and plan:

```powershell
python scripts\rename_agents_to_hostname.py --dry-run --export-csv
```

Apply interactively, export everything to `output\`:

```powershell
python scripts\rename_agents_to_hostname.py --export-csv
```

Non-interactive (e.g. scheduled job):

```powershell
python scripts\rename_agents_to_hostname.py --yes --export-csv
```

Roll back a prior run using its manifest:

```powershell
python scripts\rename_agents_to_hostname.py `
    --rollback output\manifests\2026-04-23T12-00-00Z_manifest.json `
    --export-csv
```

### Output layout

Outputs land under `output/` (configurable with `--output-dir`):

```
output/
├── snapshots/
│   ├── <timestamp>_before.csv
│   ├── <timestamp>_after.csv
│   ├── <timestamp>_rollback_before.csv
│   └── <timestamp>_rollback_after.csv
├── manifests/
│   └── <timestamp>_manifest.json        # rollback manifest (input to --rollback)
└── reports/
    ├── <timestamp>_plan.csv
    ├── <timestamp>_verification.csv
    └── <timestamp>_summary.json
```

### Command reference

| Flag                 | Description                                                              |
| -------------------- | ------------------------------------------------------------------------ |
| `--dry-run`          | Show the plan but make no changes.                                       |
| `--yes`              | Skip interactive prompts. Required for non-interactive runs.             |
| `--export-csv`       | Export before/after snapshots, plan, and verification report to CSV.     |
| `--no-manifest`      | Do not write a rollback manifest (not recommended).                      |
| `--rollback PATH`    | Roll back using a manifest produced by a prior run.                      |
| `--agent-type TYPE`  | `endpoint-agent` (default) or `enterprise-agent`.                        |
| `--include-deleted`  | Include deleted/uninstalled agents.                                      |
| `--output-dir DIR`   | Override the output base directory (default `output/`).                  |
| `--delay SECONDS`    | Pause between `PATCH` calls (default `0.1`).                             |
| `--verbose`, `-v`    | Debug logging (never logs the token).                                    |

### Exit codes

| Code | Meaning                                                              |
| ---- | -------------------------------------------------------------------- |
| `0`  | Success (all planned changes applied and verified, or nothing to do).|
| `1`  | User aborted at the confirmation prompt.                             |
| `2`  | Configuration, API, or manifest error.                               |
| `3`  | Run completed but one or more changes failed or did not verify.      |

### Safety notes

- The script only ever writes to agents whose current **Name** differs from
  their **`computerName`**. Agents without a `computerName` or whose
  hostname exceeds the API's 255-character limit are automatically skipped
  with a reason recorded in the plan.
- Nothing is modified until you confirm (or pass `--yes`).
- The rollback manifest is written **immediately after a successful PATCH**
  batch so a partial run can still be undone.
- `--rollback` warns if the manifest's account group (`aid`) does not match
  your current environment; it will refuse to continue without a confirm.

## Configuration reference

All configuration is read from the environment (typically via `.env`):

| Variable                      | Required | Description                                                            |
| ----------------------------- | -------- | ---------------------------------------------------------------------- |
| `THOUSANDEYES_BEARER_TOKEN`   | yes      | OAuth Bearer token used in `Authorization: Bearer <token>`.            |
| `THOUSANDEYES_AID`            | no       | Account Group ID (`aid`). Uses the token's default group if omitted.   |
| `THOUSANDEYES_API_BASE_URL`   | no       | Override the API base URL. Must be HTTPS. Default `https://api.thousandeyes.com/v7`. |
| `THOUSANDEYES_HTTP_TIMEOUT`   | no       | HTTP timeout in seconds. Default `30`.                                 |
| `THOUSANDEYES_MAX_RETRIES`    | no       | Max automatic retries for 429 / 5xx responses. Default `3`.            |

## Outputs and git

All script outputs land under `output/` (configurable with
`--output-dir`). This directory is **never committed to git** — it is
ignored in `.gitignore` along with `.env`:

- `output/snapshots/` — before / after CSV snapshots
- `output/reports/`   — plan, verification, and run-summary files
- `output/manifests/` — JSON rollback manifests

These files contain agent identifiers, hostnames, and operational state.
Treat them as internal: store them somewhere access-controlled if you need
to retain audit evidence, and do not paste them into chat or tickets
without review.

If you ever see `output/` or a `.env` file staged for commit, stop and run:

```bash
git rm --cached -r output/ .env
```

...then commit the updated `.gitignore`.

## Troubleshooting

| Symptom | Likely cause & fix |
| --- | --- |
| `python : The term 'python' is not recognized...` | Python is not installed or wasn't added to PATH. Re-run the installer from step 0 with **Add to PATH** checked, then reopen VS Code. |
| `.ps1 cannot be loaded because running scripts is disabled on this system` | PowerShell execution policy. Run once: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, then retry `Activate.ps1`. |
| Prompt doesn't show `(.venv)` | The venv isn't active in this terminal. Run `.\.venv\Scripts\Activate.ps1` again, or open a new terminal after selecting the interpreter (step 3). |
| `ModuleNotFoundError: No module named 'dotenv'` (or `'requests'`) | Dependencies not installed in the active venv. Run `pip install -r requirements.txt` with `(.venv)` active. |
| `THOUSANDEYES_BEARER_TOKEN is not set.` | `.env` is missing or wasn't saved. Run `Copy-Item .env.example .env`, edit with `notepad .env`, save, retry. |
| API error `401 Unauthorized` | Token is invalid, expired, or revoked. Regenerate per [Getting your ThousandEyes API token](#getting-your-thousandeyes-api-token). |
| API error `403 Forbidden` | Token is valid but lacks permission, or you are targeting the wrong account group. Set `THOUSANDEYES_AID=<accountGroupId>` in `.env`. |
| API error `429 Too Many Requests` | Rate limited. The client auto-retries (default `THOUSANDEYES_MAX_RETRIES=3`). For large runs, keep `--delay 0.1` or increase it. |
| `OSError: [WinError 123]` or similar on OneDrive paths | OneDrive can hold files open. Close any CSVs you have open in Excel before re-running a script. |
| Table rendering looks misaligned | Terminal is too narrow. Maximize the window or use `--format json` / `--format csv --output ...`. |

To get more detail during a run, add `--verbose` to any script. The
token is still **never** printed, even at debug verbosity.

## Further reading

See [`docs/endpoint-agents.md`](docs/endpoint-agents.md) for details on the
underlying API, pagination, and how to extend the tooling with additional
scripts.

## License

Internal Cisco use. Add a license file before sharing externally.
