.DEFAULT_GOAL := help

UV ?= uv
NPM ?= npm

PYTHON_EXAMPLES := $(patsubst examples/python/%/Makefile,%,$(wildcard examples/python/*/Makefile))
TYPESCRIPT_EXAMPLES := $(patsubst examples/typescript/%/Makefile,ts-%,$(wildcard examples/typescript/*/Makefile))

.PHONY: help setup setup-gemini setup-ts $(PYTHON_EXAMPLES) $(TYPESCRIPT_EXAMPLES)
.PHONY: battleship arena arena-gemini live-demos negotiation approval release-review release-review-gemini procurement

help:
	@printf '%s\n' \
	  'Run an example with make <target>.' \
	  '' \
	  'Setup' \
	  '  setup                  Python environment with SQLite support' \
	  '  setup-gemini           Python 3.13 environment for ADK and Gemini' \
	  '  setup-ts               TypeScript package and example dependencies' \
	  '' \
	  'Demo shortcuts' \
	  '  battleship             Play the Battleship agent on port 8790' \
	  '  arena                  Watch the Battleship arena on port 8793' \
	  '  arena-gemini           Watch Gemini vs Hunter on port 8793' \
	  '  negotiation, approval  Open both demo views on port 8794' \
	  '  release-review         Review release evidence with ADK' \
	  '  release-review-gemini  Add a Gemini summary to the review' \
	  '  procurement            Run the Gemini negotiation on port 8795' \
	  '' \
	  'Example directory targets'
	@printf '  %s\n' $(PYTHON_EXAMPLES) $(TYPESCRIPT_EXAMPLES)

setup:
	"$(UV)" sync --project packages/python --locked --inexact --extra sqlite

setup-gemini:
	"$(UV)" sync --project examples/python/13_release_reviewer --python 3.13

setup-ts:
	"$(NPM)" --prefix packages/typescript ci
	"$(NPM)" --prefix packages/typescript run build
	+$(MAKE) -C examples/typescript/10_persistence_lite setup
	+$(MAKE) -C examples/typescript/11_production_path setup

$(PYTHON_EXAMPLES):
	+$(MAKE) -C "examples/python/$@"

$(TYPESCRIPT_EXAMPLES):
	+$(MAKE) -C "examples/typescript/$(patsubst ts-%,%,$@)"

battleship: 11_battleship_lite
release-review: 13_release_reviewer
procurement: 14_procurement_lite
negotiation approval: live-demos

arena arena-gemini:
	+$(MAKE) -C examples/python/11_battleship_lite "$@"

release-review-gemini:
	+$(MAKE) -C examples/python/13_release_reviewer gemini

live-demos:
	+$(MAKE) -C packages/python/examples/live_demos
