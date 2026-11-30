"""The editions of the write-up, derived from the git history of a clone of the publishing repository.

An edition is a commit whose message begins "feat(writeup): edition N: what changed" (the prefix is web.edition_prefix);
edition 1 is the commit that added writeup/handout.pdf. For each: its number, date (UTC, to the minute), description,
commit, and the SHA-256 and size of its handout at that commit. The record is written to writeup/editions.json when
the write-up is imported and committed with it, so that the site, built in CI from a blobless clone, never has to read
the old PDFs.
"""
from __future__ import annotations

import datetime
import hashlib
import re
import subprocess
from pathlib import Path

from .util import now_utc, sha256

SCHEMA = "readback/web-editions/1"


class EditionError(Exception):
    pass


def git(clone: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(clone), *args], capture_output=True, text=True, check=True).stdout


def blob_digest(clone: Path, commit: str, path: str):
    h, n = hashlib.sha256(), 0
    with subprocess.Popen(["git", "-C", str(clone), "cat-file", "blob", f"{commit}:{path}"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:     # closes the pipe
        for chunk in iter(lambda: proc.stdout.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
        code = proc.wait()
    if code != 0:
        raise EditionError(f"{path} is missing at commit {commit[:7]} of the publishing clone")
    return h.hexdigest(), n


def utc_minute(stamp: str) -> str:
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def published(clone: Path, repository: str | None, prefix: str = "feat(writeup): edition") -> list:
    """Every edition in the history of the clone, oldest first. The clone must hold the whole history, and, when a
    repository "owner/name" is given, must be a clone of it."""
    clone = Path(clone)
    if git(clone, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise EditionError(f"{clone} is a shallow clone; the editions need the whole history (git fetch --unshallow)")
    if repository:
        origin = git(clone, "remote", "get-url", "origin").strip()
        if not re.search(rf"github\.com[:/]{re.escape(repository)}(?:\.git)?/?$", origin):
            raise EditionError(f"{clone} is not a clone of {repository} (origin is {origin})")
    pattern = re.compile(re.escape(prefix) + r" (\d+): (.+)", re.S)
    added = git(clone, "log", "--diff-filter=A", "--format=%H", "--", "writeup/handout.pdf").split()
    first = added[-1] if added else None
    editions = []
    for line in git(clone, "log", "--first-parent", "--reverse", "--format=%H%x1f%cI%x1f%s").splitlines():
        commit, when, subject = line.split("\x1f", 2)
        m = pattern.fullmatch(subject)
        if m:
            number, what = int(m.group(1)), m.group(2)
        elif commit == first:
            number, what = 1, re.sub(r"^[a-z]+\([^)]*\):\s*", "", subject)
        else:
            continue
        sha, size = blob_digest(clone, commit, "writeup/handout.pdf")
        tree = set(git(clone, "ls-tree", "--name-only", commit, "--", "writeup/").split())
        editions.append({"edition": number, "date": utc_minute(when), "description": what, "commit": commit,
                         "handout_sha256": sha, "handout_bytes": size,
                         **{k: True for k in ("chapters", "reading", "browse") if f"writeup/{k}" in tree}})
    numbers = [e["edition"] for e in editions]
    if numbers != list(range(1, len(numbers) + 1)):
        raise EditionError(f"the editions in the history are not numbered 1, 2, ... in order: {numbers}")
    return editions


def parse_edition(text: str):
    m = re.fullmatch(r"(?:edition\s+)?(\d+)(?:\s*:\s*(.+))?", text.strip(), flags=re.S | re.I)
    if not m:
        raise EditionError('--edition takes "N: what changed", as in the commit message "edition N: ..."')
    return int(m.group(1)), (m.group(2) or "").strip() or None


def record(handout: Path | None, repository: str | None, clone: Path | None, previous: dict | None,
           edition: str | None, prefix: str = "feat(writeup): edition", when: str | None = None) -> dict:
    """The editions.json of an import: the published editions and the current one (commit null until published)."""
    when = when or now_utc()
    if clone is not None:
        pub = published(clone, repository, prefix)
        note = None
    else:
        pub = (previous or {}).get("editions", [])
        note = "no clone of the publishing repository: the archive of the previous import was kept" if previous else \
            "no clone of the publishing repository: the archive is empty"
    sha, size = (sha256(handout), Path(handout).stat().st_size) if handout else (None, None)
    last = pub[-1] if pub else None
    new = {"date": when, "description": None, "commit": None, "handout_sha256": sha, "handout_bytes": size}
    if edition is not None:
        number, what = parse_edition(edition)
        if last and number == last["edition"]:
            if handout and last["handout_sha256"] != sha:
                raise EditionError(f"edition {number} is published with another handout; the next is {number + 1}")
            current = dict(last)
        elif number == (last["edition"] + 1 if last else 1):
            current = {"edition": number, **new, "description": what}
        else:
            raise EditionError(f"--edition {number}, but the history ends at edition {last['edition'] if last else 0} "
                               "(is the clone up to date?)")
    elif last and handout and last["handout_sha256"] == sha:
        current = dict(last)
    else:
        current = {"edition": last["edition"] + 1 if last else 1, **new}
    out = {"schema": SCHEMA,
           "about": f"Every published edition of the write-up: a commit of the publishing repository whose message begins "
                    f"with '{prefix} N:' (edition 1: the commit that added the handout), derived from its git history. "
                    "The handout of an edition stays at its commit. 'current' is the edition in this folder; its commit "
                    "is null until it is published.",
           "repository": repository,
           "handout_at_commit": f"https://raw.githubusercontent.com/{repository}/{{commit}}/writeup/handout.pdf" if repository else None,
           "current": current, "editions": pub}
    if note:
        out["note"] = note
    return out
