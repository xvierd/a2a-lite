PYTHON ?= $(GEMINI_PYTHON)
SCRIPT := pilot.py
STATE_DIR ?= build/state
ARGS := --state-dir "$(STATE_DIR)" review

include ../../python.mk

.PHONY: gemini

gemini:
	"$(PYTHON)" "$(SCRIPT)" $(ARGS) --gemini
