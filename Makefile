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

# --clear rebuilds from empty: reusing a .venv made by another Python version leaves
# compiled packages that the new interpreter cannot import.
$(STAMP): requirements.txt Makefile
	$(PYTHON) -m venv --clear .venv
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
