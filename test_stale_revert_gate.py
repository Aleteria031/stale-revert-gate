# -*- coding: utf-8 -*-
"""Self-test for stale_revert_gate.py: decision cells, then mutants that prove the cells decide.

Every cell runs in a fresh throwaway repository (v1 -> v2 of shared.py). Nothing touches the
repository you run it from.

Gate invoked directly:
  P1 revert to v1, --block                 -> blocked
  N1 new content, --block                  -> passes
  N2 new file (status A), --block          -> passes
  N3 revert + STALE_REVERT_OK=1, --block   -> passes
  W1 revert, default (warn) mode           -> exit 0 with a warning
  B1 revert, STALE_REVERT_MODE=block       -> blocked
Gate installed as .git/hooks/pre-commit (examples/pre-commit), real `git commit`:
  R1 revert, warn mode                     -> commit succeeds, warning printed
  R2 revert, STALE_REVERT_MODE=block       -> commit rejected
  R3 new content, STALE_REVERT_MODE=block  -> commit succeeds, no output

Mutants (each must flip exactly the listed cells, otherwise the harness exits 2):
  M1 membership always false  -> a pass-everything gate
  M2 membership always true   -> a block-everything gate
  M3 warn mode exits 1        -> a gate that ignores the mode
N2 and N3 never flip: N2 is filtered out before the membership test (status A), and N3 bypasses
first. They are scope-regression cells, not decision cells.

Run: python test_stale_revert_gate.py   (exit 0 = all PASS, 1 = a cell failed, 2 = harness broken)
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
GATE = HERE / "stale_revert_gate.py"
HOOK = HERE / "examples" / "pre-commit"

V1, V2, V3 = "timeout=120\n", "timeout=200\n", "timeout=300\n"


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and not k.startswith("STALE_REVERT_")}
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(extra or {})
    return env


def git(repo, *args, env=None):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                       env=env or clean_env())
    if r.returncode != 0:
        raise RuntimeError(" ".join(args) + ": " + r.stderr.decode("utf-8", "replace"))
    return r.stdout.decode("utf-8", "replace")


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def make_repo(tmp):
    repo = Path(tmp) / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "gate-test")
    git(repo, "config", "user.email", "gate-test@example.invalid")
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "config", "core.hooksPath", (Path(tmp) / "no-hooks").as_posix())
    write(repo / "shared.py", V1)
    git(repo, "add", "shared.py")
    git(repo, "commit", "-q", "-m", "v1")
    write(repo / "shared.py", V2)
    git(repo, "add", "shared.py")
    git(repo, "commit", "-q", "-m", "v2")
    return repo


# name -> (staged change, gate args, env, via real commit, expect_blocked, expect_output)
CELLS = {
    "P1": ("revert", ["--block"], {}, False, True, True),
    "N1": ("new", ["--block"], {}, False, False, False),
    "N2": ("newfile", ["--block"], {}, False, False, False),
    "N3": ("revert", ["--block"], {"STALE_REVERT_OK": "1"}, False, False, False),
    "W1": ("revert", [], {}, False, False, True),
    "B1": ("revert", [], {"STALE_REVERT_MODE": "block"}, False, True, True),
    "R1": ("revert", None, {}, True, False, True),
    "R2": ("revert", None, {"STALE_REVERT_MODE": "block"}, True, True, True),
    "R3": ("new", None, {"STALE_REVERT_MODE": "block"}, True, False, False),
}


def stage(repo, change):
    if change == "revert":
        write(repo / "shared.py", V1)
        return ["shared.py"]
    if change == "new":
        write(repo / "shared.py", V3)
        return ["shared.py"]
    if change == "newfile":
        write(repo / "new.py", V1)
        return ["new.py"]
    raise AssertionError("unknown change " + change)


def run_cell(name, gate):
    change, args, env_extra, real_commit, want_block, want_out = CELLS[name]
    with tempfile.TemporaryDirectory(prefix="stale_revert_gate_") as tmp:
        repo = make_repo(tmp)
        paths = stage(repo, change)
        env = clean_env(env_extra)
        if real_commit:
            hooks = Path(tmp) / "hooks"
            hooks.mkdir()
            shutil.copyfile(HOOK, hooks / "pre-commit")
            shutil.copyfile(gate, hooks / "stale_revert_gate.py")
            os.chmod(hooks / "pre-commit", 0o755)
            git(repo, "config", "core.hooksPath", hooks.as_posix())
            env["STALE_REVERT_PYTHON"] = Path(sys.executable).as_posix()
            git(repo, "add", *paths)
            r = subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "t"],
                               capture_output=True, env=env, timeout=120)
            blocked = r.returncode != 0
            if not blocked and git(repo, "log", "-1", "--format=%s").strip() != "t":
                blocked = True  # commit reported success but did not land
        else:
            git(repo, "add", *paths)
            r = subprocess.run([sys.executable, str(gate), *args], cwd=str(repo),
                               capture_output=True, env=env, timeout=120)
            blocked = r.returncode != 0
        out = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
        ok = blocked == want_block and bool(out) == want_out
        detail = "%s blocked=%s output=%s (expect blocked=%s output=%s)" % (
            name, blocked, bool(out), want_block, want_out)
        return ok, detail + ("" if ok else "\n" + out)


MUTATIONS = (
    ("M1-never-match", "        if staged_blob in older:",
     "        if False and staged_blob in older:", {"P1", "W1", "B1", "R1", "R2"}),
    ("M2-always-match", "        if staged_blob in older:",
     "        if True or staged_blob in older:", {"N1", "R3"}),
    ("M3-mode-ignored", "    return 1 if block else 0", "    return 1", {"W1", "R1"}),
)


def main():
    results = []
    for name in CELLS:
        ok, line = run_cell(name, GATE)
        print(("PASS " if ok else "FAIL ") + line)
        results.append(ok)
    if not all(results):
        print("TOTAL FAIL - %d/%d cells passed" % (sum(results), len(results)))
        return 1

    source = GATE.read_text(encoding="utf-8")
    for mname, target, replacement, expected in MUTATIONS:
        if source.count(target) != 1:
            print("ERR %s - mutation target not found exactly once; update the harness" % mname)
            return 2
        with tempfile.TemporaryDirectory(prefix="stale_revert_mutant_") as td:
            mutant = Path(td) / "stale_revert_gate.py"
            mutant.write_text(source.replace(target, replacement), encoding="utf-8")
            flipped = {name for name in CELLS if not run_cell(name, mutant)[0]}
        if flipped != expected:
            print("ERR %s - flipped cells differ: expected=%s actual=%s"
                  % (mname, sorted(expected), sorted(flipped)))
            return 2
        print("CAUGHT %s (flipped %s)" % (mname, sorted(flipped)))

    print("TOTAL %d/%d PASS - mutants %d/%d CAUGHT" % (
        len(results), len(results), len(MUTATIONS), len(MUTATIONS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
