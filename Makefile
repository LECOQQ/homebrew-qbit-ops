# Purpose: The development workflow of homebrew-qbit-ops.
# Scope: Install, run, quality gates and upkeep of the homebrew-tap project.
# Composition: Assembled from the core, stack and brick fragments of the project template.

SHELL := /bin/bash
.SHELLFLAGS := -eo pipefail -c
MAKEFLAGS += --no-print-directory
.DEFAULT_GOAL := help
.NOTPARALLEL:

PROJECT_NAME := homebrew-qbit-ops
STACK := homebrew-tap

# The installs that check the formulae are not users: keep them out of the public
# counts of Homebrew.
export HOMEBREW_NO_ANALYTICS := 1

# The stack and the bricks append to these lists; `check`, `check-fast` and
# `ci` run them in the order they were registered.
CHECK_TARGETS :=
CHECK_FAST_TARGETS :=
CI_TARGETS :=
DOCTOR_TOOLS := git make python3

.PHONY: doctor info check check-fast ci template-update
# Template engine used by `template-update`, pinned to the version the project
# was generated with. Override COPIER to use another invocation.
COPIER_VERSION := 9.19.1
COPIER ?= uvx --from copier==$(COPIER_VERSION) copier

doctor: ## diag: Check the required local tools
	@missing=0; \
	for command in $(DOCTOR_TOOLS); do \
		if command -v "$$command" >/dev/null 2>&1; then \
			printf '[OK] %s\n' "$$command"; \
		else \
			printf '[MISSING] %s\n' "$$command" >&2; \
			missing=1; \
		fi; \
	done; \
	exit "$$missing"

info: ## diag: Show project and environment information
	@printf 'Project: %s\n' "$(PROJECT_NAME)"
	@printf 'Stack: %s\n' "$(STACK)"
	@printf 'Branch: %s\n' "$$(git branch --show-current 2>/dev/null || true)"

check: ## qa: Run every required check, the push and pull request gate
	@$(MAKE) $(CHECK_TARGETS)

check-fast: ## qa: Run the fast local checkpoint (not a substitute for `make check`)
	@$(MAKE) $(CHECK_FAST_TARGETS)

ci: ## qa: Run what the CI runs: the complete checks, then the CI-only ones
	@$(MAKE) check
	@if [ -n "$(strip $(CI_TARGETS))" ]; then $(MAKE) $(CI_TARGETS); fi

# Copier exits 0 on a merge conflict, so the recipe looks for the conflict
# itself. The marker is assembled so that this file never matches it. A lock
# left behind its manifest is then refreshed: the CI and the image install
# from the lock and refuse a stale one.
template-update: ## dev: Apply a newer version of the project template (VCS_REF=<tag> to choose it; clean tree required)
	@if [ -n "$$(git status --porcelain)" ]; then \
		printf 'ERROR: the working tree is not clean; commit or stash first.\n' >&2; \
		exit 1; \
	fi
	@$(COPIER) update --defaults $(if $(VCS_REF),--vcs-ref $(VCS_REF))
	@marker='<<<<<<<'; \
	unmerged="$$(git diff --name-only --diff-filter=U)"; \
	marked="$$(grep -rIl --exclude-dir=.git --exclude-dir=.venv --exclude-dir=node_modules -e "$$marker before updating" . || true)"; \
	if [ -n "$$unmerged$$marked" ]; then \
		printf 'ERROR: the update left conflicts; resolve them, then commit:\n%s\n%s\n' "$$unmerged" "$$marked" >&2; \
		exit 1; \
	fi

.PHONY: install hooks-install syntax format format-check lint audit tap build test

# Every formula of the tap, found once: the targets below all read these lists.
FORMULA_FILES := $(sort $(wildcard Formula/*.rb))
FORMULAE := $(basename $(notdir $(FORMULA_FILES)))
# brew names a tap <owner>/<name> in lowercase, for the repository
# <owner>/homebrew-<name>.
TAP ?= lecoqq/qbit-ops

# The checks `make check` runs say so and succeed where Homebrew is absent;
# the targets only `make ci` runs (build, test) fail instead, so that a green
# `make ci` always means the formulas were installed and tested.
SKIP_WITHOUT_BREW = command -v brew >/dev/null 2>&1 || { printf 'brew is not installed: %s skipped here (make ci needs Homebrew).\n' '$@'; exit 0; }
REQUIRE_BREW = command -v brew >/dev/null 2>&1 || { printf 'ERROR: brew is not installed: %s needs Homebrew (https://brew.sh).\n' '$@' >&2; exit 1; }
# `brew audit` and `brew install` take a formula of a tap, not a path. In the CI
# Homebrew/actions/setup-homebrew taps and trusts the checkout; this does the
# same locally (a Homebrew without `brew trust` needs no trust). The snippet is
# inlined in the recipes, not run through a recursive `$(MAKE)`: a recipe line
# that calls `$(MAKE)` runs even under `make --dry-run`.
LINK_TAP = dir="$$(brew --repository)/Library/Taps/$(word 1,$(subst /, ,$(TAP)))/homebrew-$(word 2,$(subst /, ,$(TAP)))"; \
	if [ ! -e "$$dir" ]; then \
		mkdir -p "$$(dirname "$$dir")" && ln -s "$(CURDIR)" "$$dir" \
			&& printf 'Linked %s as the tap %s.\n' "$(CURDIR)" "$(TAP)" \
			&& { brew trust "$(TAP)" || true; }; \
	fi

DOCTOR_TOOLS += ruby
# `format-check` runs the very command of `lint`: only `lint` is registered, so
# `make check` does not run `brew style` twice. A tap has no `typecheck`: Ruby
# formulas have nothing to type-check, and the README does not cite one.
CHECK_TARGETS += syntax lint audit
CHECK_FAST_TARGETS += syntax
CI_TARGETS += build test

install: doctor hooks-install ## dev: Check that the tooling is installed and set up the Git hooks (Homebrew is only needed by lint, audit, build and test)

# pre-commit is a tool of the machine, as make is: `make doctor` checks it.
DOCTOR_TOOLS += pre-commit

# pre-commit refuses to install while core.hooksPath is set. Projects of an
# earlier template version set it themselves (.husky/_ by Husky, .githooks by
# the rust stack): that value is removed, and said; any other is left to the
# refusal of pre-commit. The pre-push stage holds no hook of the template:
# it is installed for the hooks the ai-hygiene block may bring there.
hooks-install: ## dev: Install the Git hooks of .pre-commit-config.yaml
	@if ! git rev-parse --git-dir >/dev/null 2>&1; then \
		printf 'Not a Git repository: hooks-install skipped (run it after git init).\n'; \
		exit 0; \
	fi; \
	hooks_path="$$(git config --local --get core.hooksPath || true)"; \
	case "$$hooks_path" in \
		.husky | .husky/_ | .githooks) \
			git config --local --unset-all core.hooksPath; \
			printf 'Removed core.hooksPath=%s, left by the former Git hooks: pre-commit installs them now.\n' "$$hooks_path" ;; \
	esac; \
	pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push

syntax: ## qa: Check the Ruby syntax of every formula (no Homebrew needed)
	@test -n "$(FORMULA_FILES)" || { printf 'ERROR: Formula/ holds no formula.\n' >&2; exit 1; }
	@for f in $(FORMULA_FILES); do ruby -c "$$f" || exit 1; done

format: ## qa: Fix the style of every formula with brew style --fix
	@$(REQUIRE_BREW); \
	brew style --fix $(FORMULA_FILES)

format-check: ## qa: Check the style of every formula without fixing it
	@$(SKIP_WITHOUT_BREW); \
	brew style $(FORMULA_FILES)

lint: ## qa: Check the style of every formula with brew style
	@$(SKIP_WITHOUT_BREW); \
	brew style $(FORMULA_FILES)

audit: ## qa: Audit every formula with brew audit --strict (links this checkout as a tap)
	@$(SKIP_WITHOUT_BREW); \
	$(LINK_TAP); \
	for f in $(FORMULAE); do brew audit --strict "$(TAP)/$$f" || exit 1; done

tap: ## dev: Link this checkout as the local tap, as the CI does
	@$(REQUIRE_BREW); \
	$(LINK_TAP)

build: ## qa: Install every formula from source
	@$(REQUIRE_BREW); \
	$(LINK_TAP); \
	for f in $(FORMULAE); do brew install --build-from-source "$(TAP)/$$f" || exit 1; done

test: ## qa: Run the test block of every installed formula
	@$(REQUIRE_BREW); \
	for f in $(FORMULAE); do brew test "$(TAP)/$$f" || exit 1; done

.PHONY: check-docs check-ai check-versions

CHECK_TARGETS += check-versions check-docs check-ai

check-docs: ## qa: Verify every Markdown link and repository path resolves
	@python3 scripts/check_doc_links.py

check-ai: ## qa: Enforce commit provenance, no generated artefacts, house style
	@python3 scripts/check_ai_hygiene.py

check-versions: ## qa: Verify that Dockerfiles, workflows and manifests follow the version pins
	@python3 scripts/check_tool_versions.py

.PHONY: agents-init check-agents

CHECK_TARGETS += check-agents

agents-init: ## dev: Link this checkout to the local agent harness (memory and rules stay untracked)
	@command -v ai-hygiene >/dev/null 2>&1 || { \
		printf 'MISSING: ai-hygiene. Install it, then run `make agents-init` again.\n' >&2; \
		exit 1; \
	}
	@ai-hygiene init "$(CURDIR)"

check-agents: ## qa: Run the agent harness invariants (no-op without .agents or ai-hygiene)
	@if [ ! -e .agents ]; then \
		printf 'SKIP: no .agents in this checkout.\n'; \
	elif ! command -v ai-hygiene >/dev/null 2>&1; then \
		printf 'SKIP: ai-hygiene is not installed; .agents is not checked.\n'; \
	else \
		ai-hygiene check; \
	fi

.PHONY: secrets vulns
CI_TARGETS += secrets

# gitleaks: the local binary when installed, else its official image. Neither
# is a Python or Node dependency, so `make install` does not fetch them.
# The tool images are pinned `tag@digest`: Renovate moves both together.
# renovate: datasource=docker depName=zricethezav/gitleaks
GITLEAKS_VERSION := v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
GITLEAKS_IMAGE := zricethezav/gitleaks:$(GITLEAKS_VERSION)
# `dir` scans the working tree, `git` the history. gitleaks 8.18 renamed its
# own verbs, so the scope stays a project word and `detect` stays in use.
GITLEAKS_SCOPE ?= dir
GITLEAKS_SOURCE_FLAGS = $(if $(filter dir,$(GITLEAKS_SCOPE)),--no-git,)

# Rules of the project go in `.gitleaks.local.toml` (`[[rules]]` tables only):
# the scan reads it appended to `.gitleaks.toml`, so the model rules stay.
GITLEAKS_LOCAL := .gitleaks.local.toml

secrets: ## qa: Scan for committed credentials with gitleaks (GITLEAKS_SCOPE=dir|git; rules of the project in .gitleaks.local.toml)
	@case "$(GITLEAKS_SCOPE)" in dir|git) ;; \
		*) printf "Unknown GITLEAKS_SCOPE '%s'. Use 'dir' (working tree) or 'git' (history).\n" "$(GITLEAKS_SCOPE)" >&2; exit 2 ;; \
	esac
	@config=.gitleaks.toml; scratch=; \
	trap 'test -z "$$scratch" || rm -rf "$$scratch"' EXIT; \
	if test -f $(GITLEAKS_LOCAL); then \
		scratch=$$(mktemp -d) && chmod 755 "$$scratch" \
			&& cat .gitleaks.toml $(GITLEAKS_LOCAL) > "$$scratch/gitleaks.toml" \
			&& chmod 644 "$$scratch/gitleaks.toml" && config="$$scratch/gitleaks.toml"; \
	fi; \
	if command -v gitleaks >/dev/null 2>&1; then \
		gitleaks detect --source . $(GITLEAKS_SOURCE_FLAGS) \
			-c "$$config" --no-banner --redact; \
	elif command -v docker >/dev/null 2>&1; then \
		docker run --rm -v "$(CURDIR):/repo:ro" -v "$$config:/gitleaks.toml:ro" -w /repo \
			-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/repo $(GITLEAKS_IMAGE) \
			detect --source . $(GITLEAKS_SOURCE_FLAGS) \
			-c /gitleaks.toml --no-banner --redact; \
	else \
		printf 'MISSING: gitleaks. Install it (https://github.com/gitleaks/gitleaks) or provide Docker.\n' >&2; \
		exit 1; \
	fi

# osv-scanner: the local binary when installed, else its official image.
# `scripts/osv_gate.py` turns the report into a verdict: a vulnerability in a
# locked dependency fails, one in the operating system of an image is listed.
# renovate: datasource=docker depName=ghcr.io/google/osv-scanner
OSV_VERSION := v2.8.1@sha256:d643fe87a1690564aad3675d994a2b602b03ac8284f54ee832b2222d0c0c2612
OSV_IMAGE := ghcr.io/google/osv-scanner:$(OSV_VERSION)
OSV_LOCKFILES := 
OSV_TMP := .osv

vulns: ## qa: Scan the lockfiles for known vulnerabilities with osv-scanner (needs the network)
	@printf 'No lockfile to scan: this stack locks no dependency, osv-scanner is skipped.\n'

.PHONY: osv test-scripts

CHECK_TARGETS += test-scripts

# The resources of a formula are pinned by hand and no lockfile lists them, so
# `vulns` cannot see them. `osv` is not part of `check`: it needs the network
# and fails when a new advisory appears, which no change of the checkout can
# prevent. The CI runs it from its own workflow, on pull requests and weekly.
osv: ## qa: Fail when a formula resource has a known advisory in OSV (needs the network)
	@python3 scripts/osv_check.py $(FORMULA_FILES)

test-scripts: ## qa: Run the unit tests of the helper scripts (no network)
	@python3 -m unittest discover -s tests -q

.PHONY: sast

# Static analysis, report only: findings are listed and the target succeeds;
# SAST_STRICT=1 makes them fail it. The engine is Semgrep CE (installed with
# uv at the pinned version); SAST_ENGINE=opengrep runs Opengrep instead. Both
# read the same rules, downloaded at scan time at the pinned commits into a
# cache outside the repository (SAST_HOME), never copied into it.
# renovate: datasource=pypi depName=semgrep
SEMGREP_VERSION := 1.190.0
# renovate: datasource=github-releases depName=opengrep/opengrep
OPENGREP_VERSION := v2.2.0
# renovate: datasource=git-refs depName=https://github.com/semgrep/semgrep-rules branch=develop
SEMGREP_RULES_REF := 58d30412abfcfc47500ad2c6ffd5915741b18916
# renovate: datasource=git-refs depName=https://github.com/trailofbits/semgrep-rules branch=main
TRAILOFBITS_RULES_REF := 8297d55f4249fb8e16941303931aa839c45b8ce8
SEMGREP_RULES_PATHS := yaml/github-actions/security
TRAILOFBITS_RULES_PATHS := yaml/github-actions

sast: ## qa: Scan the code with Semgrep CE (SAST_ENGINE=opengrep for Opengrep, SAST_STRICT=1 fails on findings; needs uv and the network once)
	@SEMGREP_VERSION=$(SEMGREP_VERSION) OPENGREP_VERSION=$(OPENGREP_VERSION) \
		SEMGREP_RULES_REF=$(SEMGREP_RULES_REF) TRAILOFBITS_RULES_REF=$(TRAILOFBITS_RULES_REF) \
		SEMGREP_RULES_PATHS="$(SEMGREP_RULES_PATHS)" TRAILOFBITS_RULES_PATHS="$(TRAILOFBITS_RULES_PATHS)" \
		scripts/sast.sh

# One help section per category tag; every documented target carries one of
# dev, qa, use or diag (enforced by the template test suite). A category with
# no target yet is an empty section, not an error.
define help_section
@echo "$(1):"
@{ grep -hE '^[a-zA-Z0-9_-]+:.*?## $(2): ' $(MAKEFILE_LIST) || true; } \
	| awk 'BEGIN {FS = ":.*?## $(2): "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'
@echo ""
endef

.PHONY: help

help: ## diag: Show this help
	$(call help_section,Development,dev)
	$(call help_section,Quality,qa)
	$(call help_section,Local usage,use)
	$(call help_section,Diagnostics,diag)
