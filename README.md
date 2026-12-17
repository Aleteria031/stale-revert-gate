# stale-revert-gate

A git `pre-commit` hook that warns when a commit would silently undo recent work.

When several writers share one working tree (people, AI coding agents, scripts), one of them can stage a file it read a while ago. The commit succeeds, but it replaces the file with an older version and every change made since then is gone from `HEAD`. Nothing fails, and the working tree may still look fine.

This hook checks each modified file you are about to commit. If the staged content is byte-for-byte identical to an earlier revision of the same file (and different from `HEAD`), it prints which file and which revision it would revert to. By default it only warns; in block mode it rejects the commit.

It is one Python file using only the standard library. It does not guess, merge or edit anything: the only signal is an exact match between blob ids.

## Install

Requirements: git and Python 3.8 or newer (tested with 3.14).

```
git clone https://github.com/Aleteria031/stale-revert-gate.git
cp stale-revert-gate/stale_revert_gate.py  YOUR_REPO/.git/hooks/
cp stale-revert-gate/examples/pre-commit   YOUR_REPO/.git/hooks/pre-commit
chmod +x YOUR_REPO/.git/hooks/pre-commit
```

If the repository already has a `pre-commit` hook, keep it and add one line to it instead: `python3 "$(git rev-parse --git-path hooks)/stale_revert_gate.py" || exit 1`. If you use `core.hooksPath`, copy both files into that directory.

## Usage

The hook runs on every `git commit`. On a hit, warn mode prints a message like this and lets the commit through:

```
[stale-revert-gate] WARNING (commit will proceed) — staged content exactly matches an older revision of the same path.
  · config.py → reverting to revision 3f2a9c1e (all intervening changes will be lost).
  Unstage the file with `git restore --staged <path>`, or reload the latest revision and stage only your changes.
  If you intended this revert, set `STALE_REVERT_OK=1` to bypass the check.
```

Settings (environment variables read by the hook):

| Variable | Effect |
|---|---|
| `STALE_REVERT_MODE=block` | reject the commit on a hit (exit 1) |
| `STALE_REVERT_OK=1` | skip the check for this commit, e.g. `STALE_REVERT_OK=1 git commit ...` |
| `STALE_REVERT_PYTHON` | interpreter to use (default: `python3`, then `python`) |
| `STALE_REVERT_GATE` | path to `stale_revert_gate.py` (default: next to the hook) |

You can also run the script by hand inside a repository with staged changes:

```
python stale_revert_gate.py [--block] [--depth N]
```

`--depth N` sets how many past revisions of each file are compared (default 20).

## Self-test

```
cd stale-revert-gate
python test_stale_revert_gate.py
```

It builds throwaway repositories in a temporary directory and checks nine cases: a revert, new content, a new file and the bypass in block mode; warn mode; block mode set by environment variable; and three real `git commit` runs through `examples/pre-commit` (warn, block, clean commit). It then applies three deliberate bugs to a copy of the script (never match, always match, ignore the mode) and confirms each one makes the expected cases fail. Exit code 0 means all cases passed and all three bugs were caught; 2 means the test harness itself no longer matches the script.

## Limitations

- **Intended reverts look the same as accidents.** Reverting a commit, re-applying a change someone else removed, or deleting a block you added earlier all produce a file identical to an older revision. The hook cannot tell these apart, which is why warn mode is the default. Use `STALE_REVERT_OK=1` for those commits in block mode.
- **How often it fires in ordinary repositories.** Replaying the rule over the last 500 commits of three public Python projects (pallets/flask, psf/requests, encode/httpx; 1,500 commits, 3,621 file changes) gave 30 commits with a hit, about 2%. 14 were clearly intended (explicit reverts, re-applied changes, removed temporary pins or workarounds); the other 16 could not be classified from the commit message (version, dependency, link and formatting changes); none was confirmed as an accidental stale overwrite. These projects use pull requests and do not share a working tree, so they say nothing about how well the hook catches the accident it targets. In the author's own multi-agent repository (181 files, last 200 revisions each), the rule matched only the one real incident and its later re-application. Block mode makes sense for repositories where several writers commit from the same working tree.
- Only modified files are checked. New and deleted files are not.
- Only the last `--depth` revisions of each file are compared.
- A stale copy that was edited before committing differs from every past revision and is not detected.
- If git cannot be read (for example, a broken repository), the hook prints why and lets the commit through.

## Related tools

- [merge-on-commit](https://github.com/d86e/merge-on-commit) targets the same problem from the other side: it estimates which version a writer started from (using file modification times) and commits a three-way merge automatically. Use it if you want stale commits merged rather than reported.
- [pre-commit](https://pre-commit.com/) manages hooks across repositories. This hook does not ship a `.pre-commit-hooks.yaml`; install it as a plain git hook as shown above.

## License

MIT. See [LICENSE](LICENSE).
