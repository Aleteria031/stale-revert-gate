# -*- coding: utf-8 -*-
"""Stale revert gate for Git's `pre-commit` hook.

## What it catches

The gate flags a staged blob that **exactly matches an older revision of the
same path but differs from HEAD**. This pattern suggests that someone staged
a stale copy of a file, overwriting all intervening changes.

By default, the gate prints a warning and lets the commit proceed.
Use `--block` or `STALE_REVERT_MODE=block` to block the commit.

## Why

This happened in a repository where multiple sessions (humans and AI agents)
committed changes from a shared working tree. One session raised a setting
from 120 to 200 and committed it. A few minutes later, another session included
**a stale copy of the same file** in its commit, reverting the setting to 120.
The working tree still showed 200, so everything looked fine until someone
checked `git show HEAD:<path>`. When sessions share a repository, **a successful
commit is no guarantee that your changes will stay in HEAD**.

## Why pre-commit

By the time a post-commit check detects the revert, it has already reached
HEAD. Recovery gets more expensive as other sessions build on top of it.
The pre-commit hook runs regardless of who initiates the commit (a human,
an agent, or an IDE).

## False positives

A retrospective review of the author's multi-agent repository (181 paths
across the last 200 revisions) found only two matches. Both came from the
incident above (one revert and one reapplication). With no background noise
in that review, the gate relies on **exact matches alone**, without thresholds
or heuristics. Set `STALE_REVERT_OK=1` to bypass the check. Commit message
keywords cannot serve as a bypass because the pre-commit hook runs **before**
the commit message is finalized.

There are two known false positive patterns. Both are intentional reverts.

1. **Reapplying a change** — You restore a change that another session removed.
   The resulting blob matches the one in the earlier commit that introduced
   your change.
2. **Removing an addition** — You deliberately remove a block you previously
   added. The file becomes byte-for-byte identical to the revision immediately
   before that addition. A routine example is removing code from its original
   location after moving the functionality elsewhere.

**Why can't the gate tell them apart?** The gate checks only whether blobs
are identical. Accidental reverts and both intentional cases look exactly
the same by that measure. Distinguishing them would require knowing the
author's intent, but the pre-commit hook has only the tree and its history.

**Why not narrow the rule?** Doing so would compromise its one clear
advantage, the absence of background noise. An exemption for changes made
within the last N hours would miss the very incident that prompted this
gate (a revert just minutes after the original commit). A one-line manual
bypass costs less for the rare intentional cases. When you bypass the gate,
record the reason in your commit message.

## Scope and limits

- The gate checks only modified files (`--diff-filter=M`). New files (A)
  have no history, and deletions (D) fall outside this type of revert.
- The gate checks the last 20 revisions per path, configurable with `--depth N`.
  It cannot detect stale copies older than that window.
- If you **edit a stale copy before committing it**, the resulting blob will
  differ from every prior revision and escape detection.
- If the gate cannot complete a check (for example, because of a Git error),
  it fails open, printing a message and allowing the commit to proceed.
"""
import argparse
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEPTH = 20
ZERO = "0" * 40


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(" ".join(args) + ": " + r.stderr.decode("utf-8", "replace"))
    return r.stdout.decode("utf-8", "replace")


def staged_changes():
    """Return [(path, head_blob, staged_blob)] for modified paths only."""
    # `--no-abbrev` is required. By default, `--raw` shortens SHA hashes to 7 characters,
    # which prevents them from matching the 40-character hashes returned by cat-file.
    raw = git("diff", "--cached", "--raw", "-z", "--no-abbrev", "--diff-filter=M")
    fields = raw.split("\0")
    out = []
    i = 0
    while i + 1 < len(fields):
        meta, path = fields[i], fields[i + 1]
        i += 2
        if not meta.startswith(":"):
            continue
        parts = meta.split()
        if len(parts) < 5:
            continue
        old, new = parts[2], parts[3]
        if old == ZERO or new == ZERO or old == new:
            continue
        out.append((path, old, new))
    return out


def older_blobs(path, head_blob, depth=DEPTH):
    """Return {blob: commit} for the last `depth` revisions of the path, excluding the HEAD blob."""
    revs = git("rev-list", "-n", str(depth + 1), "HEAD", "--", path).split()
    if not revs:
        return {}
    spec = "".join(r + ":" + path + "\n" for r in revs)
    proc = subprocess.run(["git", "cat-file", "--batch-check"],
                          input=spec.encode("utf-8"), capture_output=True)
    found = {}
    for rev, line in zip(revs, proc.stdout.decode("utf-8", "replace").splitlines()):
        parts = line.split()
        if len(parts) != 3 or parts[1] != "blob":
            continue
        blob = parts[0]
        if blob == head_blob:
            continue
        found.setdefault(blob, rev)
    return found


def parse_args(argv):
    ap = argparse.ArgumentParser(
        description="Warn (or block) when a staged file equals an older revision of itself.")
    ap.add_argument("--block", action="store_true",
                    help="exit 1 on a hit (default: warn and exit 0). "
                         "Same as STALE_REVERT_MODE=block.")
    ap.add_argument("--depth", type=int, default=DEPTH,
                    help="revisions per path to compare against (default %d)" % DEPTH)
    a = ap.parse_args(argv)
    if a.depth < 1:
        ap.error("--depth must be >= 1")
    return a


def main(argv=None):
    a = parse_args(argv)
    if os.environ.get("STALE_REVERT_OK") == "1":
        return 0
    block = a.block or os.environ.get("STALE_REVERT_MODE") == "block"
    try:
        changes = staged_changes()
    except Exception as exc:  # Fail open, but report why the check could not run.
        print("[stale-revert-gate] Skipped — failed to read staged changes: %s" % exc, file=sys.stderr)
        return 0

    hits = []
    for path, head_blob, staged_blob in changes:
        try:
            older = older_blobs(path, head_blob, a.depth)
        except Exception as exc:
            print("[stale-revert-gate] Skipped — failed to read history for %s: %s" % (path, exc),
                  file=sys.stderr)
            continue
        if staged_blob in older:
            hits.append((path, older[staged_blob]))

    if not hits:
        return 0

    print("[stale-revert-gate] %s — staged content exactly matches an older revision of the same path."
          % ("BLOCKED" if block else "WARNING (commit will proceed)"))
    for path, rev in hits:
        print("  · %s → reverting to revision %s (all intervening changes will be lost)." % (path, rev[:8]))
    print("  Unstage the file with `git restore --staged <path>`, or reload the latest revision and stage only your changes.")
    print("  If you intended this revert, set `STALE_REVERT_OK=1` to bypass the check.")
    return 1 if block else 0


if __name__ == "__main__":
    sys.exit(main())
