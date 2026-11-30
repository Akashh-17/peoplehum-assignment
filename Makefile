# Works on Linux, macOS and Windows. Needs Python 3.10 or newer.
-include .env
export

ifeq ($(OS),Windows_NT)
  PYTHON ?= python
  VENV_PY := .venv/Scripts/python.exe
else
  PYTHON ?= python3
  VENV_PY := .venv/bin/python
endif
STAMP := .venv/.installed

.PHONY: setup run test eval lint

setup: $(STAMP)

$(STAMP): requirements.txt
	$(PYTHON) -m venv .venv
	$(VENV_PY) -m pip install --quiet --disable-pip-version-check -r requirements.txt
	$(VENV_PY) -c "open('$(STAMP)', 'w').close()"

run: $(STAMP)
	$(VENV_PY) -m gamemaster

test: $(STAMP)
	$(VENV_PY) -m pytest -q

# Needs the app running in another terminal (make run).
eval: $(STAMP)
	$(VENV_PY) eval/run_eval.py

lint: $(STAMP)
	$(VENV_PY) -m ruff check gamemaster tests eval
