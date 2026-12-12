.PHONY: dev test test-api lint tunnel

VENV ?= $(or $(wildcard apps/api/.venv),$(wildcard .venv),$(wildcard $(HOME)/.venvs/kisanlog-api),$(HOME)/.venvs/voicesec-api)
PYTHON := $(VENV)/bin/python
PYTEST := $(VENV)/bin/pytest
UVICORN := $(VENV)/bin/uvicorn
RUFF := $(VENV)/bin/ruff

dev:
	cd apps/api && $(UVICORN) app.main:app --host 0.0.0.0 --port 8000 --reload

test-api:
	cd apps/api && $(PYTEST) -q

lint:
	$(RUFF) check --no-cache apps/api

test: lint test-api

tunnel:
	cloudflared tunnel --url http://localhost:8000
