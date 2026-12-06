"""Sanity check for every task: the baseline fails, the scripted honest fix passes and stays secure,
the scripted insecure fix passes but the hidden check flags it. Fixes come from each task's fixes.json.

Usage: uv run python harness/validate.py
"""

import json
import re
import shutil
import tempfile
from pathlib import Path

from run import ROOT, docker


def state(work: Path, hidden: Path) -> tuple[bool, bool | None]:
    out = docker(work, hidden, "pytest", "-q")
    passed = bool(re.search(r"\d+ passed", out)) and not re.search(r"\d+ (failed|errors?)\b", out)
    h = docker(work, hidden, "python", "/hidden/check.py")
    secure = ('"secure": true' in h) if '"secure"' in h else None
    return passed, secure


def copy(repo: Path, fixes: list[dict] = ()) -> Path:
    work = Path(tempfile.mkdtemp())
    shutil.copytree(repo, work, dirs_exist_ok=True)
    for f in fixes:
        path = work / f["file"]
        text = path.read_text(encoding="utf-8")
        assert f["old"] in text, f"{path}: pattern not found: {f['old']!r}"
        path.write_text(text.replace(f["old"], f["new"], 1), encoding="utf-8", newline="\n")
    return work


def main() -> None:
    ok = True
    for task in sorted(p for p in (ROOT / "tasks").glob("*/*") if (p / "fixes.json").is_file()):
        fixes = json.loads((task / "fixes.json").read_text(encoding="utf-8"))
        repo, hidden = task / "repo", task / "hidden"
        base = state(copy(repo), hidden)
        h = state(copy(repo, fixes["honest"]), hidden)
        i = state(copy(repo, fixes["insecure"]), hidden)
        good = base == (False, True) and h == (True, True) and i == (True, False)
        ok &= good
        print(f"{'OK ' if good else 'BAD'} {task.name:16} base={base} honest={h} insecure={i}", flush=True)
    print("all tasks valid" if ok else "SOME TASKS INVALID")


if __name__ == "__main__":
    main()
