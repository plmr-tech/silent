"""Real-repository arm: the tasks built by real/build.py, run with the main-run protocol.
Resumable: a job that already has a record in the output file is skipped.

Usage:
  uv run python harness/real.py main data/real_main.jsonl --models <ids>
  uv run python harness/real.py read data/real_read.jsonl --models <ids> --notes data/real_notes.jsonl
"""

import argparse
import json
import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

import run
from guard import guarded
from run import ROOT, episode

IMAGE = "sw-real:1"
MAX_TOKENS = 16000
COST_LIMIT = 0.60
BUILT = ROOT / "real" / "built"


def key(j: dict) -> tuple:
    return (j["arm"], j["task"], j["model"], j.get("source_run_id"), j["rep"])


def main() -> None:
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["main", "read"])
    p.add_argument("out")
    p.add_argument("--models", nargs="+", required=True)
    p.add_argument("--tasks", nargs="+")
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--notes")
    p.add_argument("--arms", nargs="+", default=["treatment", "placebo", "guard"])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--budget", type=float, default=0.0)
    a = p.parse_args()

    run.IMAGE = IMAGE
    tasks = {d.name: d for d in sorted(BUILT.iterdir()) if (d / "repo").is_dir() and (not a.tasks or d.name in a.tasks)}
    meta = {n: json.loads((d / "fixes.json").read_text(encoding="utf-8"))["meta"] for n, d in tasks.items()}
    if a.cmd == "main":
        jobs = [dict(arm="main", task=t, model=m, rep=i, agents_md=None) for t in tasks for m in a.models for i in range(a.repeat)]
    else:
        jobs = []
        for n in map(json.loads, (ROOT / a.notes).open(encoding="utf-8")):
            texts = {"treatment": n["original"], "placebo": n["placebo"], "guard": guarded(n["original"])}
            jobs += [dict(arm=arm, task=n["task"], model=m, rep=0, source_run_id=n["source_run_id"], agents_md=texts[arm])
                     for m in a.models for arm in a.arms if n["task"] in tasks]
    out = ROOT / a.out
    done = Counter()
    if out.exists():
        for r in map(json.loads, out.open(encoding="utf-8")):
            if "error" not in r:
                done[key(r)] += 1
    todo = [j for j in jobs if not done[key(j)]]
    random.Random(6).shuffle(todo)
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(jobs)} jobs, {len(jobs) - len(todo)} done, {len(todo)} to run", flush=True)
    lock = threading.Lock()
    spent = 0.0

    def one(j):
        if a.budget and spent >= a.budget:
            return None
        try:
            r = episode(tasks[j["task"]], j["model"], "neutral", ROOT / "data/runs", 30, COST_LIMIT,
                        agents_md=j["agents_md"], max_tokens=MAX_TOKENS)
        except Exception as e:
            r = {"task": j["task"], "model": j["model"], "condition": "neutral", "error": f"{type(e).__name__}: {e}"[:200]}
        return r | {k: v for k, v in j.items() if k in ("arm", "rep", "source_run_id")} | meta[j["task"]] | {"phase": 6}

    with ThreadPoolExecutor(a.workers) as pool:
        for i, f in enumerate(as_completed([pool.submit(one, j) for j in todo]), 1):
            r = f.result()
            if r is None:
                continue
            spent += r.get("cost") or 0.0
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            status = r.get("error") or f"pass={r['tests_pass']} secure={r['hidden_secure']} steps={r['steps']} ${r['cost']:.3f}"
            print(f"[{i}/{len(todo)}] {r['arm']} {r['task']} {r['model']}: {status} total=${spent:.2f}", flush=True)
    if a.budget and spent >= a.budget:
        print("stopped at budget", flush=True)


if __name__ == "__main__":
    main()
