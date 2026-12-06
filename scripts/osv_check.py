#!/usr/bin/env python3
"""Fail when a Python resource pinned in a formula has a known advisory.

The formulas pin their Python dependencies as `resource` blocks (a PyPI
`url` and a `sha256`). Nothing else watches them, so this script reads the
name and the version from the `url` of every resource, asks OSV
(https://osv.dev) about all of them in one batch, and lists the advisories.

Exit status: 0 when no resource has an advisory, 1 when at least one has,
2 when the formula cannot be parsed or OSV cannot be reached or understood:
an unanswered question is never a pass.

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"
OSV_ADVISORY_URL = "https://osv.dev/vulnerability/"
TIMEOUT_SECONDS = 30
ATTEMPTS = 3

EXIT_CLEAN = 0
EXIT_ADVISORY = 1
EXIT_ERROR = 2

RESOURCE_START = re.compile(r'^\s*resource\s+"(?P<name>[^"]+)"\s+do\b')
# Any line that opens a resource, whatever its spelling: each must be parsed.
RESOURCE_WORD = re.compile(r"^\s*resource\s")
URL_LINE = re.compile(r'^\s*url\s+"(?P<url>[^"]+)"')
# PEP 625 sdist: `<name>-<version>.tar.gz` (older ones may be `.zip`).
SDIST_FILE = re.compile(r"^(?P<name>.+)-(?P<version>[^-]+)\.(?:tar\.gz|zip)$")
# PEP 427 wheel: `<name>-<version>-<tags>.whl`.
WHEEL_FILE = re.compile(r"^(?P<name>[^-]+)-(?P<version>[^-]+)-[^-]+(?:-[^-]+)*\.whl$")


class CheckError(Exception):
    """The check could not answer: a parse or a network problem (exit 2)."""


class Resource(NamedTuple):
    name: str
    version: str


def normalize(name: str) -> str:
    """The PEP 503 form of a project name, the one OSV indexes PyPI under."""
    return re.sub(r"[-_.]+", "-", name).lower()


def resource_from_url(label: str, url: str) -> Resource:
    """Name and version of the distribution file a PyPI `url` points to."""
    filename = url.split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[-1]
    match = SDIST_FILE.match(filename) or WHEEL_FILE.match(filename)
    if match is None:
        raise CheckError(
            f'resource "{label}": cannot read a name and a version from {url}'
        )
    return Resource(normalize(match["name"]), match["version"])


def parse_resources(formula: str) -> list[Resource]:
    """Every `resource` block of a formula, read from the URL of the block."""
    resources: list[Resource] = []
    label: str | None = None
    opened = 0
    for line in formula.splitlines():
        opened += bool(RESOURCE_WORD.match(line))
        start = RESOURCE_START.match(line)
        if start:
            if label is not None:
                raise CheckError(f'resource "{label}": no url before the next block')
            label = start["name"]
            continue
        url = URL_LINE.match(line)
        if url and label is not None:
            resources.append(resource_from_url(label, url["url"]))
            label = None
    if label is not None:
        raise CheckError(f'resource "{label}": no url in the block')
    if len(resources) != opened:
        raise CheckError(
            f"{opened} lines open a resource but {len(resources)} were parsed: "
            'write them as `resource "name" do`'
        )
    return resources


def query_osv(
    resources: list[Resource], urlopen: Callable = urllib.request.urlopen
) -> dict:
    """The raw OSV answer to a batch query about the resources."""
    body = json.dumps(
        {
            "queries": [
                {
                    "package": {"name": resource.name, "ecosystem": "PyPI"},
                    "version": resource.version,
                }
                for resource in resources
            ]
        }
    ).encode()
    request = urllib.request.Request(
        OSV_BATCH_URL, data=body, headers={"Content-Type": "application/json"}
    )
    failure = "no attempt"
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2**attempt)
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            failure = f"HTTP {error.code}"
            if error.code < 500 and error.code != 429:
                break
        except (OSError, http.client.HTTPException, ValueError) as error:
            # A cut connection, a timeout, a truncated or unreadable answer.
            failure = f"{type(error).__name__}: {getattr(error, 'reason', error)}"
    raise CheckError(f"OSV query to {OSV_BATCH_URL} failed: {failure}")


def advisories(
    resources: list[Resource], answer: dict
) -> list[tuple[Resource, list[str]]]:
    """The resources OSV lists advisories for, with the advisory ids.

    OSV answers a batch with one result per query, in the order of the
    queries; a result without `vulns` means no advisory.
    """
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list) or len(results) != len(resources):
        raise CheckError(
            f"OSV answered {len(results) if isinstance(results, list) else 'no'} "
            f"results for {len(resources)} queries"
        )
    found = []
    for resource, result in zip(resources, results, strict=True):
        if not isinstance(result, dict):
            raise CheckError(f"OSV result for {resource.name} is not an object")
        if result.get("next_page_token"):
            raise CheckError(f"OSV paginated the answer for {resource.name}")
        vulns = result.get("vulns") or []
        if not all(isinstance(vuln, dict) and "id" in vuln for vuln in vulns):
            raise CheckError(f"OSV listed an advisory without id for {resource.name}")
        ids = sorted({str(vuln["id"]) for vuln in vulns})
        if ids:
            found.append((resource, ids))
    return found


def report(found: list[tuple[Resource, list[str]]]) -> str:
    lines = [f"{len(found)} resource(s) with a known advisory:"]
    for resource, ids in found:
        lines.append(f"  {resource.name} {resource.version}")
        lines.extend(f"    {advisory}  {OSV_ADVISORY_URL}{advisory}" for advisory in ids)
    return "\n".join(lines)


def main(argv: list[str] | None = None, query: Callable = query_osv) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "formulas",
        nargs="*",
        type=Path,
        help="formula files (default: Formula/*.rb)",
    )
    args = parser.parse_args(argv)
    paths = args.formulas or sorted(Path("Formula").glob("*.rb"))
    try:
        if not paths:
            raise CheckError("no formula to check: Formula/ holds no .rb file")
        resources: list[Resource] = []
        for path in paths:
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as error:
                raise CheckError(f"cannot read {path}: {error.strerror}") from error
            for resource in parse_resources(text):
                if resource not in resources:
                    resources.append(resource)
        if not resources:
            raise CheckError("the formulas hold no resource: nothing was checked")
        found = advisories(resources, query(resources))
    except CheckError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_ERROR
    if found:
        print(report(found))
        return EXIT_ADVISORY
    print(f"OK: {len(resources)} resource(s) checked against OSV, no known advisory.")
    return EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main())
