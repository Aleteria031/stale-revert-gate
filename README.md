# stale-revert-gate

A git `pre-commit` hook that warns, or optionally blocks, when a staged file is byte-for-byte identical to an older revision of itself, which usually means a commit is about to silently undo recent work.

When several writers share one working tree (people, AI coding agents, scripts), one of them can stage a copy of a file it read a while ago. The commit succeeds with no error or conflict, but it replaces the file with that older version, and every change made to the file since then disappears from `HEAD`. Nobody notices until someone looks at `git show HEAD:<file>`.

For each modified file you are about to commit, the hook compares the staged content with the last 20 committed revisions of the same file. If it matches one of them exactly (and differs from `HEAD`), it prints the file and the revision it would revert to. By default it only warns; in block mode it rejects the commit. The comparison uses git blob ids (the hash of a file's content), so there are no thresholds or guesses, and the hook never edits or merges anything. It is one Python file using only the standard library.

## Install

Requirements: git and Python 3.11 or newer (tested with 3.11, 3.12 and 3.14; older versions are untested). Git runs hooks with its own `sh`, also on Windows (Git for Windows), so the hook file works there too; run the commands below in a POSIX shell such as Git Bash.

First check whether the repository already has a hook: `ls YOUR_REPO/.git/hooks/pre-commit`.

If it does not:

```
git clone https://github.com/Aleteria031/stale-revert-gate.git
cp stale-revert-gate/stale_revert_gate.py  YOUR_REPO/.git/hooks/
cp stale-revert-gate/examples/pre-commit   YOUR_REPO/.git/hooks/pre-commit
chmod +x YOUR_REPO/.git/hooks/pre-commit
```

If it does, copy only `stale_revert_gate.py` into `YOUR_REPO/.git/hooks/` and add this line to the existing hook (use `python` instead of `python3` if that is your interpreter's name):

```
python3 .git/hooks/stale_revert_gate.py || exit 1
```

Git runs hooks from the top of the working tree, so the relative path works. If you set `core.hooksPath`, copy the files into that directory instead and change the path in the line above to match.

## Usage

The hook runs on every `git commit`. On a hit, warn mode prints a message like this and lets the commit through:

```
[stale-revert-gate] WARNING (commit will proceed) — staged content exactly matches an older revision of the same path.
  · config.py → reverting to revision 3f2a9c1e (all intervening changes will be lost).
  Unstage the file with `git restore --staged <path>`, or reload the latest revision and stage only your changes.
  If you intended this revert, set `STALE_REVERT_OK=1` to bypass the check.
```

Environment variables:

| Variable | Read by | Effect |
|---|---|---|
| `STALE_REVERT_MODE=block` | script | reject the commit on a hit (exit 1) |
| `STALE_REVERT_OK=1` | script | skip the check for this commit |
| `STALE_REVERT_PYTHON` | `examples/pre-commit` only | interpreter to use (default: `python3`, then `python`) |
| `STALE_REVERT_GATE` | `examples/pre-commit` only | path to `stale_revert_gate.py` (default: next to the hook) |

To make block mode permanent for a repository, add `export STALE_REVERT_MODE=block` near the top of `.git/hooks/pre-commit`.

To bypass the check for one commit:

- POSIX shell or Git Bash: `STALE_REVERT_OK=1 git commit -m "..."`
- PowerShell: `$env:STALE_REVERT_OK = "1"; git commit -m "..."; Remove-Item Env:STALE_REVERT_OK`

You can also run the script by hand from the top of a repository with staged changes:

```
python3 .git/hooks/stale_revert_gate.py [--block] [--depth N]
```

`--depth N` sets how many past revisions of each file are compared (default 20).

## Self-test

```
cd stale-revert-gate
python3 test_stale_revert_gate.py
```

It builds throwaway repositories in a temporary directory and checks nine cases: a revert, new content, a new file and the bypass in block mode; warn mode; block mode set by environment variable; and three real `git commit` runs through `examples/pre-commit` (warn, block, clean commit). It then applies three deliberate bugs to a copy of the script (never match, always match, ignore the mode) and confirms that each one makes the expected cases fail.

Exit codes: 0 means every case passed and every deliberate bug was caught; 1 means a case failed; 2 means a deliberate bug was not caught as expected, or the test could not find the line it modifies (the test no longer fits the script).

## Limitations

- **Intended reverts look the same as accidents.** Reverting a commit, re-applying a change someone else removed, or deleting a block you added earlier all produce a file identical to an older revision. The hook cannot tell these apart, which is why warn mode is the default. In block mode, use `STALE_REVERT_OK=1` for those commits.
- **How often it fires in ordinary repositories.** Replaying the rule with the default depth of 20 over the last 500 commits of three public Python projects (pallets/flask, psf/requests, encode/httpx; 1,500 commits, 3,621 file changes) gave 30 commits with a hit, about 2%. 14 were clearly intended (explicit reverts, re-applied changes, removed temporary pins or workarounds); the other 16 could not be classified from the commit message (version, dependency, link and formatting changes); none was confirmed as an accidental stale overwrite. This measures how often the hook speaks up when nothing is wrong. It does not measure how many real accidents it catches: these projects use pull requests and do not share a working tree, so the accident it targets is unlikely to occur in them.
- **Where it came from.** The hook was written after a real incident in the author's repository, where several agents commit from one working tree. A retrospective scan there (181 files, the last 200 revisions of each) found the rule matching only that incident and its later re-application. That is a single repository and a single incident, not a detection rate. The author's suggestion is to start in warn mode and switch to block mode only if several writers commit from the same working tree and the warnings stay rare.
- Only modified files are checked. New and deleted files are not.
- Only the last `--depth` revisions of each file are compared.
- A stale copy that was edited before committing differs from every past revision and is not detected.
- If the hook cannot read the staged changes or a file's history from git (for example, a git command fails), it prints why and lets the commit through.

## Related tools

- [merge-on-commit](https://github.com/d86e/merge-on-commit) targets the same problem from the other side: it estimates which version a writer started from (using file modification times) and commits a three-way merge automatically. Use it if you want stale commits merged rather than reported.
- [pre-commit](https://pre-commit.com/) manages hooks across repositories. This hook does not ship a `.pre-commit-hooks.yaml`; install it as a plain git hook as shown above.

## License

MIT. See [LICENSE](LICENSE).
