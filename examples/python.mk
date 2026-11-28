.DEFAULT_GOAL := run

REPO_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)
PYTHON ?= $(REPO_ROOT)/packages/python/.venv/bin/python
GEMINI_PYTHON ?= $(REPO_ROOT)/examples/python/13_release_reviewer/.venv/bin/python
SCRIPT ?= agent.py

.PHONY: run

run:
	"$(PYTHON)" "$(SCRIPT)" $(ARGS)
