# Checks of the tap, the same as its CI (.github/workflows/lint.yml).
.PHONY: check-fast check ci

# Ruby syntax of every formula: one Ruby cannot parse makes the tap uninstallable.
check-fast:
	@set -e; for f in Formula/*.rb; do ruby -c "$$f" >/dev/null; done; echo "formula syntax: ok"

# Homebrew's own style rules when brew is installed; the CI runs them on every push.
check: check-fast
	@if command -v brew >/dev/null 2>&1; then brew style Formula/; else echo "brew not installed: brew style runs in the CI"; fi

ci: check
