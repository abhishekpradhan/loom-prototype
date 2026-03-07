PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; elif command -v python3 >/dev/null 2>&1; then echo python3; fi)
LOOM ?= $(shell if [ -x .venv/bin/loom ]; then echo .venv/bin/loom; elif command -v loom >/dev/null 2>&1; then command -v loom; else echo loom; fi)
VENV ?= .venv
RELEASE_VENV ?= .venv-release-smoke

ifeq ($(strip $(PYTHON)),)
$(error Could not find a Python interpreter. Install python3.13 or create .venv first.)
endif

.PHONY: venv install test lint coverage check dist smoke release-smoke

venv:
	python3.13 -m venv $(VENV)

install:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m unittest discover -v -s loom/tests -p 'test_*.py'

lint:
	$(PYTHON) -m ruff check .

coverage:
	$(PYTHON) -m coverage run -m unittest discover -v -s loom/tests -p 'test_*.py'
	$(PYTHON) -m coverage report
	$(PYTHON) -m coverage report --include='loom/patch.py' --fail-under=90
	$(PYTHON) -m coverage report --include='loom/cli.py' --fail-under=92

check: lint coverage test

dist:
	rm -rf build dist
	$(PYTHON) -m build

smoke:
	$(LOOM) check examples/multi_functions.loom
	$(LOOM) run examples/multi_functions.loom --fn add --args 2 3
	$(LOOM) compile examples/multi_functions.loom --emit llvm-ir > /tmp/loom.ll
	$(LOOM) validate examples/multi_functions.loom --patch examples/patches/replace_add_rhs.json --typecheck
	$(LOOM) patch examples/multi_functions.loom --patch examples/patches/replace_add_rhs.json --out /tmp/patched.loom
	$(LOOM) run /tmp/patched.loom --fn add --args 2 3
	$(LOOM) validate examples/multi_functions.loom --patch examples/patches/atomic_replace_add_rhs.json --typecheck
	$(LOOM) patch examples/multi_functions.loom --patch examples/patches/atomic_replace_add_rhs.json --out /tmp/patched-atomic.loom
	$(LOOM) run /tmp/patched-atomic.loom --fn add --args 2 3

release-smoke: dist
	rm -rf $(RELEASE_VENV)
	python3.13 -m venv $(RELEASE_VENV)
	$(RELEASE_VENV)/bin/python -m pip install --upgrade pip
	$(RELEASE_VENV)/bin/python -m pip install "$$(ls -1 dist/loom_prototype-*.whl | head -n 1)"
	$(RELEASE_VENV)/bin/loom check examples/multi_functions.loom
	$(RELEASE_VENV)/bin/loom run examples/multi_functions.loom --fn add --args 2 3
	$(RELEASE_VENV)/bin/loom compile examples/multi_functions.loom --emit llvm-ir > /tmp/loom-release.ll
	$(RELEASE_VENV)/bin/loom validate examples/multi_functions.loom --patch examples/patches/replace_add_rhs.json --typecheck
	$(RELEASE_VENV)/bin/loom patch examples/multi_functions.loom --patch examples/patches/replace_add_rhs.json --out /tmp/patched-release.loom
	$(RELEASE_VENV)/bin/loom run /tmp/patched-release.loom --fn add --args 2 3
	$(RELEASE_VENV)/bin/loom validate examples/multi_functions.loom --patch examples/patches/atomic_replace_add_rhs.json --typecheck
	$(RELEASE_VENV)/bin/loom patch examples/multi_functions.loom --patch examples/patches/atomic_replace_add_rhs.json --out /tmp/patched-release-atomic.loom
	$(RELEASE_VENV)/bin/loom run /tmp/patched-release-atomic.loom --fn add --args 2 3
