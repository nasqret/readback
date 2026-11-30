"""Stamps: the edition, the date and the commit of every section of the site.

A commit of the private working copy does not exist publicly, so a commit is linked only when the site is built in
the public repository (GitHub's runner sets GITHUB_REPOSITORY to the configured publishing repository). Any other
build, on a laptop or in a private copy, shows the date and the words "local build".
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .util import esc, run, short_date


class Stamper:
    def __init__(self, root: Path | None, repository: str | None, env=None):
        self.root = Path(root).resolve() if root else None
        self.repository = repository
        env = os.environ if env is None else env
        self.public = bool(repository) and env.get("GITHUB_REPOSITORY") == repository
        self.sha_env = env.get("GITHUB_SHA", "") if self.public else ""
        self.url = f"https://github.com/{repository}" if repository else None
        self.is_repo = False
        if self.root and (self.root / ".git").exists():
            top = run(["git", "rev-parse", "--show-toplevel"], cwd=self.root)
            self.is_repo = top.returncode == 0 and Path(top.stdout.strip()).resolve() == self.root

    def last_commit(self, *paths: str):
        """(sha, date) of the last commit that touched the paths (git log -1 --format=%H%x09%cs -- paths); (None, None)
        outside a repository or for a path that was never committed."""
        if not self.is_repo:
            return None, None
        r = run(["git", "log", "-1", "--format=%H%x09%cs", "--", *paths], cwd=self.root)
        out = r.stdout.strip()
        if r.returncode != 0 or "\t" not in out:
            return None, None
        sha, date = out.split("\t")
        return sha, date

    def commit_ref(self, sha) -> str:
        """A linked short hash in the public build; "local build" otherwise (nothing in a public build without a sha)."""
        if self.public and sha and self.url:
            return f'commit <a href="{self.url}/commit/{esc(sha)}"><code>{esc(sha[:7])}</code></a>'
        return "" if self.public else "local build"

    def stamp(self, *paths: str, edition=None, date=None, prefix: str = "") -> str:
        """[prefix ·] [edition N ·] date · commit. For a section of the write-up the edition and its date are those of
        the current edition; otherwise the date is that of the last commit that touched the paths."""
        sha, cdate = self.last_commit(*paths)
        parts = [prefix] if prefix else []
        if edition is not None:
            parts.append(f"edition {edition}")
        if date or cdate:
            parts.append(short_date(date or cdate))
        ref = self.commit_ref(sha)
        if ref:
            parts.append(ref)
        return " · ".join(parts)

    def last_changed(self, *paths: str) -> str:
        sha, date = self.last_commit(*paths)
        ref = self.commit_ref(sha)
        return "last changed " + (short_date(date) if date else "date unknown") + (f" · {ref}" if ref else "")

    def head(self):
        """(sha of the commit that the site is built from or None, date of the last commit or None)."""
        sha, date = self.last_commit()
        if self.public:
            built = self.sha_env if re.fullmatch(r"[0-9a-f]{40}", self.sha_env) else sha
            return built, date
        return None, date

    def built_from(self) -> str:
        sha, date = self.head()
        if sha and self.url:
            return f'Built from commit <a href="{self.url}/commit/{esc(sha)}"><code>{esc(sha[:7])}</code></a>'
        return "Local build of the working copy" + (f", last commit of {short_date(date)}" if date else "")
