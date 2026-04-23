# Convenience targets for Enduser-Tools.
#
# Intended for Linux / macOS where `make` is available by default.
# Windows users should prefer PowerShell commands in the README or the
# VS Code tasks in `.vscode/tasks.json`.
#
# Usage:
#   make setup                # create venv + install deps
#   make list                 # python scripts/list_endpoint_agents.py
#   make list-csv             # export agents to output/agents.csv
#   make rename-dry           # dry-run the rename-to-hostname flow
#   make rename               # interactive rename-to-hostname
#   make rollback-last        # roll back using the most recent manifest
#   make clean-output         # delete local output/ (snapshots, reports, manifests)

SHELL := /bin/bash

PY ?= python3
VENV := .venv
VENV_BIN := $(VENV)/bin
VENV_PY := $(VENV_BIN)/python
VENV_PIP := $(VENV_BIN)/pip

.DEFAULT_GOAL := help

.PHONY: help
help:
	@echo "Targets:"
	@echo "  setup         Create venv and install dependencies"
	@echo "  list          List endpoint agents as a table"
	@echo "  list-csv      Export endpoint agents to output/agents.csv"
	@echo "  rename-dry    Preview the rename-to-hostname plan"
	@echo "  rename        Apply rename-to-hostname (interactive)"
	@echo "  rollback-last Roll back using the most recent manifest"
	@echo "  clean-output  Delete output/ (snapshots, reports, manifests)"
	@echo "  clean-venv    Delete the virtual environment"

$(VENV_PY):
	$(PY) -m venv $(VENV)
	$(VENV_PY) -m pip install --upgrade pip

.PHONY: setup
setup: $(VENV_PY)
	$(VENV_PIP) install -r requirements.txt
	@test -f .env || { \
		cp .env.example .env; \
		echo ">> Created .env from .env.example. Edit it and set THOUSANDEYES_BEARER_TOKEN."; \
	}

.PHONY: list
list: $(VENV_PY)
	$(VENV_PY) scripts/list_endpoint_agents.py

.PHONY: list-csv
list-csv: $(VENV_PY)
	$(VENV_PY) scripts/list_endpoint_agents.py --format csv --output output/agents.csv

.PHONY: rename-dry
rename-dry: $(VENV_PY)
	$(VENV_PY) scripts/rename_agents_to_hostname.py --dry-run --export-csv

.PHONY: rename
rename: $(VENV_PY)
	$(VENV_PY) scripts/rename_agents_to_hostname.py --export-csv

.PHONY: rollback-last
rollback-last: $(VENV_PY)
	$(VENV_PY) scripts/rollback_last.py

.PHONY: clean-output
clean-output:
	rm -rf output/

.PHONY: clean-venv
clean-venv:
	rm -rf $(VENV)
