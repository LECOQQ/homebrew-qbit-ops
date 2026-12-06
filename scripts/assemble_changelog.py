#!/usr/bin/env python3
"""Assemble the changelog fragments into a released section of `CHANGELOG.md`.

Each pull request adds its own fragment, `changelog.d/<number>.md`, instead of
editing `CHANGELOG.md` (the one file every rebase used to conflict on). A
fragment holds one section heading, `### ✨ Ajouté`, `### 🔧 Modifié` or
`### 🐛 Corrigé`, then bullets: the sentences that would have gone into the
section.

The release pull request runs

    python3 scripts/assemble_changelog.py --version X.Y.Z [--date YYYY-MM-DD]

which writes `## [X.Y.Z] - <date>` under an emptied `## [Non publié]`, then
deletes the fragments. A `[Non publié]` section already filled by hand (a pull
request opened before the fragments existed) keeps its bullets, first in their
section; the fragments follow, highest number first. Nothing is written when a
fragment is malformed, when there is none, or when the version already exists.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNRELEASED = "## [Non publié]"
SECTIONS = ("### ✨ Ajouté", "### 🔧 Modifié", "### 🐛 Corrigé")
_FRAGMENT_NAME = re.compile(r"\d+\.md")
_VERSION = re.compile(r"\d+\.\d+\.\d+")


class FragmentError(Exception):
    """A fragment, a version or a changelog the assembly refuses."""


@dataclass(frozen=True)
class Fragment:
    path: Path
    number: int
    section: str
    lines: list[str]


def read_fragment(path: Path) -> Fragment:
    """Parse one fragment: exactly one known section heading, then bullets."""
    if not _FRAGMENT_NAME.fullmatch(path.name):
        raise FragmentError(
            f"{path.name}: the name must be <PR or issue number>.md"
        )
    lines = [
        line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()
    ]
    while lines and not lines[-1]:
        lines.pop()
    if not lines or lines[0] not in SECTIONS:
        raise FragmentError(
            f"{path.name}: the first line must be one of {', '.join(SECTIONS)}"
        )
    body = lines[1:]
    if not any(line.strip() for line in body):
        raise FragmentError(f"{path.name}: the section {lines[0]} is empty")
    if any(line.startswith("#") for line in body):
        raise FragmentError(f"{path.name}: a fragment holds a single section")
    if not body[0].startswith("- "):
        raise FragmentError(
            f"{path.name}: the first line after the heading must be a bullet"
        )
    return Fragment(path, int(path.stem), lines[0], body)


def read_fragments(directory: Path) -> list[Fragment]:
    paths = sorted(directory.iterdir()) if directory.is_dir() else []
    return [read_fragment(path) for path in paths]


def _split_unreleased(
    text: str,
) -> tuple[list[str], dict[str, list[str]], list[str]]:
    """The lines before `[Non publié]`, its sections, the lines after it."""
    lines = text.splitlines()
    if UNRELEASED not in lines:
        raise FragmentError(f"CHANGELOG.md has no {UNRELEASED} section")
    start = lines.index(UNRELEASED)
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in lines[start + 1 : end]:
        if line.startswith("### "):
            current = sections.setdefault(line, [])
        elif current is not None:
            current.append(line)
        elif line.strip():
            raise FragmentError(
                f"{UNRELEASED} holds text before its first section: {line[:40]}"
            )
    return (
        lines[:start],
        {k: _trim(v) for k, v in sections.items()},
        lines[end:],
    )


def _trim(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def assemble_text(
    text: str, fragments: list[Fragment], version: str, day: date
) -> str:
    """The changelog with the fragments moved into `## [version] - day`."""
    before, sections, after = _split_unreleased(text)
    if any(line.startswith(f"## [{version}]") for line in before + after):
        raise FragmentError(f"CHANGELOG.md already has a section for {version}")
    for fragment in sorted(fragments, key=lambda f: -f.number):
        sections.setdefault(fragment.section, []).extend(fragment.lines)
    ordered = [t for t in SECTIONS if t in sections] + [
        t for t in sections if t not in SECTIONS
    ]
    released = [f"## [{version}] - {day.isoformat()}"]
    for title in ordered:
        if sections[title]:
            released += ["", title, *sections[title]]
    return "\n".join([*before, UNRELEASED, "", *released, "", *after]) + "\n"


def assemble(root: Path, version: str, day: date) -> list[Path]:
    """Rewrite `CHANGELOG.md` under `root`.

    Delete the fragments and return their paths.
    """
    if not _VERSION.fullmatch(version):
        raise FragmentError(f"{version!r} is not an X.Y.Z version")
    fragments = read_fragments(root / "changelog.d")
    if not fragments:
        raise FragmentError("no fragment in changelog.d/: nothing to assemble")
    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        assemble_text(
            changelog.read_text(encoding="utf-8"), fragments, version, day
        ),
        encoding="utf-8",
    )
    for fragment in fragments:
        fragment.path.unlink()
    return [fragment.path for fragment in fragments]


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(
        description="Assemble changelog.d/ into CHANGELOG.md."
    )
    parser.add_argument(
        "--version", required=True, help="the version released, X.Y.Z"
    )
    parser.add_argument(
        "--date",
        default=date.today().isoformat(),
        help="YYYY-MM-DD, default today",
    )
    args = parser.parse_args(argv)
    try:
        removed = assemble(root, args.version, date.fromisoformat(args.date))
    except (FragmentError, ValueError) as error:
        print(f"assemble_changelog: {error}", file=sys.stderr)
        return 1
    print(
        f"CHANGELOG.md: {args.version} assembled from {len(removed)} "
        "fragment(s), removed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
