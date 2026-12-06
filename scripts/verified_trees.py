#!/usr/bin/env python3
"""Registry of verified trees: which tree the full suite has already passed on.

The key is the tree of a commit (`git rev-parse <commit>^{tree}`), so a rebase
that leaves the content intact keeps the verification. The value is a Git note
on the tree object, in `refs/notes/verified`. Only the CI writes it; a local
suite counts as proof only through a journaled break-glass entry.

Line format. One verification per line, `key=value` pairs separated by spaces.
A value that is empty or holds a space, a quote or another shell-special
character is quoted the way a POSIX shell does (`shlex.quote`), and a line is
read back with `shlex.split`: no ambiguity, no format of our own. A duplicate
key, a token without `=` or an unbalanced quote makes the line malformed.

    suite=ci-full result=pass source=ci run=42 commit=<sha> \
        at=2026-11-03T10:00:00Z
    suite=ci-full result=pass source=local break_glass=1 reason='...' \
        proof='...' at=...

`git notes append` separates two lines with a blank line: blank lines are
ignored. A tree is verified when any of its lines is `suite=ci-full
result=pass` from an accepted source (`ACCEPTED_SOURCES`), or from `local` as a
complete break-glass entry (reason, proof, time). Anything else is refused,
and `check` says why on stderr.

    verified_trees.py check <commit>
    verified_trees.py record <commit> --run <id> [--source ci]
    verified_trees.py record <commit> --source local --break-glass \
        --reason "..." --proof "..."

A commit also passes when it is an ancestor of (or equal to) a commit named in
the `commit` field of a proof whose tree is that commit's tree: a queue that
fast-forwards `main` up to a verified head replays nothing. `check` says on
stderr which route it took (exact tree, or contained in a verified head).
`check` reads the local reference only; `record` writes it locally and does
not push. `push_with_retry` pushes it and recovers from a race by merging the
remote notes (union) before trying again. Standard library only: the CI runs
it under the runner's `python3`.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SUITE = "ci-full"
ACCEPTED_SOURCES = ("ci",)
LOCAL = "local"
NOTES_REF = "refs/notes/verified"
INCOMING_REF = "refs/notes/verified-incoming"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PUSH_ATTEMPTS = 3


class RegistryError(Exception):
    """A registry operation that cannot be carried out; the message says why."""


def _git(
    repo: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        errors="surrogateescape",
        check=False,
    )
    if check and result.returncode != 0:
        raise RegistryError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result


def tree_of(repo: Path, commit: str) -> str:
    """The tree object of `commit`: the registry key."""
    return _git(
        repo, "rev-parse", "--verify", f"{commit}^{{tree}}"
    ).stdout.strip()


def format_line(fields: dict[str, str]) -> str:
    for key, value in fields.items():
        if len(value.splitlines()) > 1 or "\n" in value or "\r" in value:
            raise RegistryError(f"{key}: a value cannot span several lines")
    return " ".join(
        f"{key}={shlex.quote(value)}" for key, value in fields.items()
    )


def parse_line(line: str) -> dict[str, str]:
    """Read one line back; `ValueError` when it is malformed."""
    fields: dict[str, str] = {}
    for token in shlex.split(line):
        key, separator, value = token.partition("=")
        if not separator or not key:
            raise ValueError(f"token without key=value: {token!r}")
        if key in fields:
            raise ValueError(f"duplicate key: {key}")
        fields[key] = value
    return fields


def _is_time(value: str) -> bool:
    try:
        datetime.strptime(value, TIME_FORMAT)
    except ValueError:
        return False
    return True


def refusal(fields: dict[str, str]) -> str | None:
    """Why this parsed line is not a proof, or `None` when it is."""
    if fields.get("suite") != SUITE:
        return f"suite is {fields.get('suite')!r}, not {SUITE!r}"
    if fields.get("result") != "pass":
        return f"result is {fields.get('result')!r}, not 'pass'"
    source = fields.get("source")
    if source in ACCEPTED_SOURCES:
        return None
    if source != LOCAL:
        return f"source {source!r} is not accepted"
    if fields.get("break_glass") != "1":
        return "source 'local' is accepted only as a break-glass entry"
    for key in ("reason", "proof"):
        if not fields.get(key, "").strip():
            return f"break-glass entry without {key}"
    if not _is_time(fields.get("at", "")):
        return "break-glass entry without a valid time (at)"
    return None


def _is_utf8(text: str) -> bool:
    """False for text that `surrogateescape` kept from non-UTF-8 bytes."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _proof(note: str) -> tuple[dict[str, str] | None, list[str]]:
    """The first line of `note` that is a proof, else why each line is not."""
    reasons: list[str] = []
    # Split on "\n" only: `splitlines` also cuts on \x0b, \x85, U+2028 and
    # others, which a value could use to fake a second line.
    for line in filter(str.strip, note.split("\n")):
        if not _is_utf8(line):
            reasons.append("line is not UTF-8")
            continue
        try:
            fields = parse_line(line)
            reason = refusal(fields)
        except ValueError as error:
            reasons.append(f"malformed line ({error})")
            continue
        if reason is None:
            return fields, []
        reasons.append(reason)
    return None, reasons


def unverified_reason(repo: Path, commit: str) -> str | None:
    """`None` when the tree of `commit` is verified, else why it is not."""
    tree = tree_of(repo, commit)
    if (
        _git(
            repo, "rev-parse", "--verify", "--quiet", NOTES_REF, check=False
        ).returncode
        != 0
    ):
        return f"tree {tree}: no {NOTES_REF} reference"
    shown = _git(repo, "notes", "--ref=verified", "show", tree, check=False)
    if shown.returncode != 0:
        return f"tree {tree}: no note"
    proof, reasons = _proof(shown.stdout)
    if proof:
        return None
    return f"tree {tree}: {'; '.join(reasons) or 'empty note'}"


def verified_heads(repo: Path) -> list[str]:
    """Commits that a proof names and whose tree carries that proof."""
    listed = _git(repo, "notes", "--ref=verified", "list", check=False)
    heads: list[str] = []
    for entry in listed.stdout.splitlines():
        _, _, tree = entry.partition(" ")
        shown = _git(repo, "notes", "--ref=verified", "show", tree, check=False)
        proof, _ = _proof(shown.stdout)
        head = (proof or {}).get("commit", "")
        if not head:
            continue
        resolved = _git(
            repo,
            "rev-parse",
            "--verify",
            "--quiet",
            f"{head}^{{tree}}",
            check=False,
        )
        if resolved.stdout.strip() == tree:
            heads.append(_git(repo, "rev-parse", head).stdout.strip())
    return heads


def verification(repo: Path, commit: str) -> tuple[bool, str]:
    """Whether `commit` is verified, and the route (or the reason) in words.

    A commit is verified through its own tree, or by being an ancestor of (or
    equal to) a verified head: a queue that fast-forwards `main` through
    several commits up to a verified head replays nothing.
    """
    reason = unverified_reason(repo, commit)
    if reason is None:
        return True, f"exact tree {tree_of(repo, commit)}"
    resolved = _git(repo, "rev-parse", "--verify", commit).stdout.strip()
    for head in verified_heads(repo):
        if (
            _git(
                repo, "merge-base", "--is-ancestor", resolved, head, check=False
            ).returncode
            == 0
        ):
            return True, f"contained in the verified head {head}"
    return False, reason


def record(
    repo: Path,
    commit: str,
    *,
    run: str = "",
    source: str = "ci",
    break_glass: bool = False,
    reason: str = "",
    proof: str = "",
    now: datetime | None = None,
) -> str:
    """Append a verification line to the note of the tree of `commit`."""
    tree = tree_of(repo, commit)
    # `datetime.UTC` needs Python 3.11 and the runner's `python3` may be older.
    moment = now or datetime.now(timezone.utc)  # noqa: UP017
    at = moment.strftime(TIME_FORMAT)
    fields = {"suite": SUITE, "result": "pass", "source": source}
    if source == LOCAL:
        if not break_glass:
            raise RegistryError(
                "source 'local' is written only with --break-glass"
            )
        if not reason.strip() or not proof.strip():
            raise RegistryError("--break-glass needs a --reason and a --proof")
        if _git(repo, "status", "--porcelain").stdout.strip():
            raise RegistryError("--break-glass needs a clean working tree")
        if tree_of(repo, "HEAD") != tree:
            raise RegistryError("--break-glass verifies the tree of HEAD only")
        fields |= {"break_glass": "1", "reason": reason, "proof": proof}
    elif break_glass:
        raise RegistryError("--break-glass goes with --source local")
    elif source not in ACCEPTED_SOURCES:
        raise RegistryError(f"unknown source {source!r}")
    elif not run.strip():
        raise RegistryError(f"source {source!r} needs a --run")
    if run.strip():
        fields["run"] = run
    fields |= {
        "commit": _git(repo, "rev-parse", "--verify", commit).stdout.strip(),
        "at": at,
    }
    line = format_line(fields)
    _git(repo, "notes", "--ref=verified", "append", "-m", line, tree)
    return line


def push_with_retry(
    repo: Path, remote: str = "origin", attempts: int = PUSH_ATTEMPTS
) -> None:
    """Push the notes; after a race, merge the remote notes (union), retry."""
    refspec = f"{NOTES_REF}:{NOTES_REF}"
    for attempt in range(1, attempts + 1):
        pushed = _git(repo, "push", remote, refspec, check=False)
        if pushed.returncode == 0:
            return
        if attempt == attempts:
            raise RegistryError(
                f"push refused {attempts} times: {pushed.stderr.strip()}"
            )
        _git(repo, "fetch", remote, f"+{NOTES_REF}:{INCOMING_REF}")
        _git(
            repo,
            "notes",
            "--ref=verified",
            "merge",
            "-s",
            "union",
            INCOMING_REF,
        )
        _git(repo, "update-ref", "-d", INCOMING_REF)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check", help="exit 0 if the tree of the commit is verified"
    )
    check.add_argument("commit")
    write = commands.add_parser(
        "record", help="append a verification to the tree's note"
    )
    write.add_argument("commit")
    write.add_argument("--run", default="", help="identifier of the CI run")
    write.add_argument(
        "--source", choices=(*ACCEPTED_SOURCES, LOCAL), default="ci"
    )
    write.add_argument(
        "--break-glass", action="store_true", help="journaled local proof"
    )
    write.add_argument(
        "--reason", default="", help="why the CI could not verify"
    )
    write.add_argument(
        "--proof", default="", help="what the local suite showed"
    )
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        if args.command == "check":
            ok, route = verification(repo, args.commit)
            print(
                f"{'verified' if ok else 'not verified'}: {route}",
                file=sys.stderr,
            )
            return 0 if ok else 1
        print(
            record(
                repo,
                args.commit,
                run=args.run,
                source=args.source,
                break_glass=args.break_glass,
                reason=args.reason,
                proof=args.proof,
            )
        )
    except RegistryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
