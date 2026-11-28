include ../../python.mk

.PHONY: arena arena-gemini

arena:
	"$(PYTHON)" arena.py

arena-gemini:
	ARENA_STRATEGY_A=gemini ARENA_STRATEGY_B=hunter "$(GEMINI_PYTHON)" arena.py
