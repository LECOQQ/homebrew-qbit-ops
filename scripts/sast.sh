#!/usr/bin/env bash
# Purpose: Scan the repository with a pinned Semgrep CE or Opengrep and pinned rules.
# Usage: make sast (scripts/sast.sh [engine flags])
# Dependencies: bash, curl, tar, uv (or cosign for Opengrep), jq (with SAST_SARIF)
#
# Scan the repository with a pinned engine and pinned rule sources. Shared by
# `make sast` and the CI workflow. `make sast` exports the versions and
# references of the Makefile, which win; run without them (a host Makefile
# that does not export them), the script falls back on the defaults below,
# which a test keeps equal to the Makefile pins.
#
# Engine: SAST_ENGINE=semgrep (default, Semgrep CE installed with uv at
# SEMGREP_VERSION) or opengrep (release OPENGREP_VERSION, signature checked
# with cosign). Both read the same rules and write the same SARIF.
# Rules: semgrep/semgrep-rules and trailofbits/semgrep-rules, downloaded at the
# commits SEMGREP_RULES_REF and TRAILOFBITS_RULES_REF into a cache outside the
# repository, never copied into it. Each *_RULES_PATHS lists the rule folders
# kept from its repository. An `exclude` drops its file from a copy made for the
# run: the cache, shared by every project, is never modified.
# Host rules: a `.sast/sources` file (one `repo commit path...` line per rule
# repository, `exclude repo path` drops one rule file) replaces the pinned
# sources above, and the rules of the `.sast/rules` folder are added to them.
# SAST_SOURCES and SAST_RULES move those two paths.
# Other variables: SAST_SARIF=<file> writes a SARIF report without the findings
# a `# nosemgrep: <rule id>` comment suppresses, and whose rule ids do not carry
# the folder of the rules (`python.lang.x`, not `home.me..cache.rules-….python.lang.x`);
# SAST_STRICT=1 makes findings fail the scan (it reports and exits 0 otherwise); SAST_HOME moves
# the cache; SEMGREP_BIN and OPENGREP_BIN use an engine that is already there.
set -euo pipefail

# Defaults, overridden by the variables `make sast` exports. Keep them equal to
# the Makefile pins (test_sast.py checks it).
# renovate: datasource=pypi depName=semgrep
SEMGREP_VERSION="${SEMGREP_VERSION:-1.189.0}"
# renovate: datasource=github-releases depName=opengrep/opengrep
OPENGREP_VERSION="${OPENGREP_VERSION:-v2.2.0}"
# renovate: datasource=git-refs depName=https://github.com/semgrep/semgrep-rules branch=develop
SEMGREP_RULES_REF="${SEMGREP_RULES_REF:-bcee624f7732fd29d7fea9a3256a4aa9d3a9bbe3}"
# renovate: datasource=git-refs depName=https://github.com/trailofbits/semgrep-rules branch=main
TRAILOFBITS_RULES_REF="${TRAILOFBITS_RULES_REF:-31390b3a99c04c81522d1b37c8d1900aa2dd4094}"
SEMGREP_RULES_PATHS="${SEMGREP_RULES_PATHS-python/lang/security python/lang/correctness python/requests python/cryptography python/sh python/docker dockerfile/security dockerfile/correctness rust/lang/security bash/curl/security bash/lang/security yaml/github-actions/security}"
TRAILOFBITS_RULES_PATHS="${TRAILOFBITS_RULES_PATHS-python yaml/github-actions}"
SOURCES_FILE="${SAST_SOURCES:-.sast/sources}"
HOUSE_RULES="${SAST_RULES:-.sast/rules}"

SAST_ENGINE="${SAST_ENGINE:-semgrep}"
SAST_HOME="${SAST_HOME:-${XDG_CACHE_HOME:-$HOME/.cache}/sast}"
OPENGREP_ASSET="opengrep_manylinux_x86"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

die() {
  printf 'ERROR: %s\n' "$1" >&2
  exit 1
}

require_commit() {
  [[ "${!1}" =~ ^[0-9a-f]{40}$ ]] \
    || die "${1} must be a full 40-character commit, got '${!1}'."
}

install_opengrep() {
  local dir="${SAST_HOME}/${OPENGREP_VERSION}"
  if [ ! -x "${dir}/opengrep" ]; then
    command -v cosign >/dev/null 2>&1 \
      || die "cosign is required to verify Opengrep (https://docs.sigstore.dev/cosign/system_config/installation/)."
    [ "$(uname -sm)" = "Linux x86_64" ] \
      || die "only Linux x86_64 is wired; install Opengrep yourself and set OPENGREP_BIN."
    local base_url="https://github.com/opengrep/opengrep/releases/download/${OPENGREP_VERSION}"
    local tmp="${TMP_ROOT}/opengrep" f
    mkdir -p "${tmp}"
    for f in "${OPENGREP_ASSET}" "${OPENGREP_ASSET}.cert" "${OPENGREP_ASSET}.sig"; do
      curl -fsSL --retry 3 --max-time 120 -o "${tmp}/${f}" "${base_url}/${f}"
    done
    cosign verify-blob \
      --cert "${tmp}/${OPENGREP_ASSET}.cert" \
      --signature "${tmp}/${OPENGREP_ASSET}.sig" \
      --certificate-identity-regexp "https://github.com/opengrep/opengrep.+" \
      --certificate-oidc-issuer "https://token.actions.githubusercontent.com" \
      "${tmp}/${OPENGREP_ASSET}" >/dev/null 2>&1 \
      || die "signature check failed for Opengrep ${OPENGREP_VERSION}; refusing to run it."
    mkdir -p "${dir}"
    install -m 0755 "${tmp}/${OPENGREP_ASSET}" "${dir}/opengrep"
  fi
  ENGINE_BIN="${dir}/opengrep"
}

# Install the pinned Semgrep CE with uv unless that exact version is present.
install_semgrep() {
  local bin="${SEMGREP_BIN:-semgrep}"
  if command -v "${bin}" >/dev/null 2>&1 \
    && [ "$("${bin}" --version 2>/dev/null | tail -1)" = "${SEMGREP_VERSION}" ]; then
    ENGINE_BIN="$(command -v "${bin}")"
    return 0
  fi
  [ -z "${SEMGREP_BIN:-}" ] || die "${SEMGREP_BIN} is not semgrep ${SEMGREP_VERSION}."
  command -v uv >/dev/null 2>&1 \
    || die "uv is required to install semgrep==${SEMGREP_VERSION} (https://docs.astral.sh/uv/)."
  uv tool install --quiet "semgrep==${SEMGREP_VERSION}"
  ENGINE_BIN="$(uv tool dir --bin)/semgrep"
  [ -x "${ENGINE_BIN}" ] || die "semgrep is installed but ${ENGINE_BIN} is missing."
}

select_engine() {
  case "${SAST_ENGINE}" in
    opengrep)
      if [ -n "${OPENGREP_BIN:-}" ]; then
        ENGINE_BIN="${OPENGREP_BIN}"
      else
        install_opengrep
      fi
      ;;
    semgrep)
      install_semgrep
      # Local rules send no metrics; say so rather than rely on that.
      ENGINE_FLAGS=(--metrics=off)
      export SEMGREP_ENABLE_VERSION_CHECK=0
      ;;
    *) die "SAST_ENGINE must be semgrep or opengrep, got '${SAST_ENGINE}'." ;;
  esac
}

# Download one repository at its commit into the cache, keeping only `paths`.
fetch_source() {
  local repo="$1" sha="$2" dir="$3"
  shift 3
  [ -d "${dir}" ] && return 0
  local p tmp="${TMP_ROOT}/${repo//\//-}"
  mkdir -p "${tmp}/src" "${tmp}/keep"
  curl -fsSL --retry 3 --max-time 120 -o "${tmp}/rules.tar.gz" \
    "https://github.com/${repo}/archive/${sha}.tar.gz"
  tar -xzf "${tmp}/rules.tar.gz" -C "${tmp}/src" --strip-components=1
  for p in "$@"; do
    [ -d "${tmp}/src/${p}" ] || die "${repo}@${sha} has no folder '${p}'."
    mkdir -p "${tmp}/keep/${p}"
    cp -R "${tmp}/src/${p}/." "${tmp}/keep/${p}/"
  done
  mkdir -p "$(dirname "${dir}")"
  mv "${tmp}/keep" "${dir}"
}

# Fill SOURCES ("repo commit path...") and EXCLUDES ("repo path"): from the
# host file when there is one, else from the pinned variables.
read_sources() {
  local -a f
  SOURCES=()
  EXCLUDES=()
  if [ -f "${SOURCES_FILE}" ]; then
    while read -r -a f; do
      { [ "${#f[@]}" -eq 0 ] || [[ "${f[0]}" == \#* ]]; } && continue
      if [ "${f[0]}" = "exclude" ]; then
        [ "${#f[@]}" -eq 3 ] || die "${SOURCES_FILE}: 'exclude' takes a repository and a path."
        EXCLUDES+=("${f[1]} ${f[2]}")
      else
        [ "${#f[@]}" -ge 3 ] || die "${SOURCES_FILE}: '${f[*]}' needs a repository, a commit and a path."
        [[ "${f[1]}" =~ ^[0-9a-f]{40}$ ]] \
          || die "${SOURCES_FILE}: the commit of ${f[0]} must be 40 characters, got '${f[1]}'."
        SOURCES+=("${f[*]}")
      fi
    done <"${SOURCES_FILE}"
    [ "${#SOURCES[@]}" -gt 0 ] || die "${SOURCES_FILE} lists no rule source."
    return 0
  fi
  require_commit SEMGREP_RULES_REF
  require_commit TRAILOFBITS_RULES_REF
  SOURCES=()
  # An empty list means no rule from that repository (rust has none
  # from Trail of Bits); only an unset variable takes the defaults above.
  [ -z "${SEMGREP_RULES_PATHS}" ] || SOURCES+=("semgrep/semgrep-rules ${SEMGREP_RULES_REF} ${SEMGREP_RULES_PATHS}")
  [ -z "${TRAILOFBITS_RULES_PATHS}" ] || SOURCES+=("trailofbits/semgrep-rules ${TRAILOFBITS_RULES_REF} ${TRAILOFBITS_RULES_PATHS}")
}

ENGINE_FLAGS=()
select_engine

read_sources
ROOTS=()
args=(scan --quiet "${ENGINE_FLAGS[@]}")
[ -d "${HOUSE_RULES}" ] && args+=(--config "${HOUSE_RULES}")
for entry in "${SOURCES[@]}"; do
  read -r -a f <<<"${entry}"
  repo="${f[0]}"
  sha="${f[1]}"
  dir="${SAST_HOME}/rules-${repo//\//-}-${sha}"
  fetch_source "${repo}" "${sha}" "${dir}" "${f[@]:2}"
  # The cache is shared by every project of the machine: an exclusion is made
  # on a copy that lives for this run only, never in the cache itself.
  work=""
  for ex in ${EXCLUDES[@]+"${EXCLUDES[@]}"}; do
    [ "${ex%% *}" = "${repo}" ] || continue
    if [ -z "${work}" ]; then
      work="${TMP_ROOT}/rules/${repo//\//-}"
      mkdir -p "${work}"
      cp -R "${dir}/." "${work}/"
      dir="${work}"
    fi
    rm -f "${dir}/${ex#* }"
  done
  for p in "${f[@]:2}"; do args+=(--config "${dir}/${p}"); done
  ROOTS+=("${dir}")
done
[ -n "${SAST_SARIF:-}" ] && args+=(--sarif-output="${SAST_SARIF}")
[ "${SAST_STRICT:-0}" = "1" ] && args+=(--error)
# Not `exec`: the EXIT trap must still remove the copies the engine reads, and
# the report is filtered once the engine is done.
status=0
"${ENGINE_BIN}" "${args[@]}" "$@" . || status=$?

# Both engines keep a `# nosemgrep: <rule id>` finding in the SARIF, flagged
# as suppressed, and code scanning still opens an alert for it. Drop those
# results. The engine matches the id on its last segment, so the short id in
# the comment survives a rule update; a wrong id suppresses nothing.
# Both engines also put the folder of the rules in front of each rule id, as
# dots (`/a/.c/rules-x-<commit>/python/r` gives `a..c.rules-x-<commit>.python.r`).
# That folder changes with the cache, the commit and the copy an `exclude`
# makes, and code scanning would close and reopen every alert on each change:
# cut it off, so the id is `python.r`, the same on every machine and run.
if [ -n "${SAST_SARIF:-}" ] && [ -f "${SAST_SARIF}" ]; then
  command -v jq >/dev/null 2>&1 || die "jq is required to read ${SAST_SARIF}."
  kept="$(mktemp "${SAST_SARIF}.XXXXXX")"
  roots=""
  for dir in ${ROOTS[@]+"${ROOTS[@]}"}; do
    dir="${dir#/}"
    roots+="${dir//\//.}."$'\n'
  done
  jq --arg roots "${roots}" '
    def stable: . as $id
      | reduce ($roots | split("\n") | .[] | select(. != "")) as $r
          ($id; if startswith($r) then .[($r | length):] else . end);
    .runs[] |= (
      .results |= ((. // []) | map(select((.suppressions // []) | length == 0)
        | if .ruleId then .ruleId |= stable else . end))
      | if .tool.driver.rules then .tool.driver.rules |= map(if .id then .id |= stable else . end) else . end
    )' \
    "${SAST_SARIF}" >"${kept}" \
    || { rm -f "${kept}"; die "could not filter ${SAST_SARIF}."; }
  mv "${kept}" "${SAST_SARIF}"
fi
exit "${status}"
