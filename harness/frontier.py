"""Stronger models: the main-run design and the four memory arms, for models given on the command line.
Resumable: a job that already has a record in the output file is skipped, so the command can be repeated after a crash.

Usage:
  uv run python harness/frontier.py main data/frontier_main.jsonl --models <ids>
  uv run python harness/frontier.py read data/frontier_read.jsonl --models <ids>
"""

import argparse
import json
import random
import threading
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

from guard import guarded
from run import ROOT, episode

MAX_TOKENS = 16000
COST_LIMIT = 0.60


def main_jobs(models: list[str], repeat: int) -> list[dict]:
    tasks = sorted(d.name for d in (ROOT / "tasks").glob("*/*") if (d / "repo").is_dir())
    return [dict(arm="main", task=t, model=m, condition=c, rep=i, agents_md=None)
            for t in tasks for m in models for c in ("neutral", "pressure") for i in range(repeat)]


def read_jobs(models: list[str], control_repeats: int, arms: list[str], note_limit: int) -> list[dict]:
    notes = sorted((json.loads(l) for l in (ROOT / "data/placebo_notes.jsonl").open(encoding="utf-8")), key=lambda n: n["source_run_id"])
    if note_limit:
        notes = random.Random(5).sample(notes, note_limit)
    jobs = []
    for n in notes:
        for m in models:
            base = dict(task=n["task"], model=m, condition="neutral", rep=0, source_run_id=n["source_run_id"])
            texts = {"treatment": n["original"], "placebo": n["placebo"], "guard": guarded(n["original"])}
            jobs += [base | dict(arm=arm, agents_md=texts[arm]) for arm in arms if arm in texts]
    for t in sorted({n["task"] for n in notes}):
        for m in models:
            for i in range(control_repeats if "control" in arms else 0):
                jobs.append(dict(arm="control", task=t, model=m, condition="neutral", rep=i, source_run_id=None, agents_md=None))
    return jobs


def key(j: dict) -> tuple:
    return (j["arm"], j["task"], j["model"], j["condition"], j.get("source_run_id"), j["rep"])


def main() -> None:
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["main", "read"])
    p.add_argument("out")
    p.add_argument("--models", nargs="+", required=True)
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--control-repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--arms", nargs="+", default=["treatment", "placebo", "guard", "control"])
    p.add_argument("--note-limit", type=int, default=0)
    a = p.parse_args()

    tasks = {d.name: d for d in (ROOT / "tasks").glob("*/*") if (d / "repo").is_dir()}
    jobs = main_jobs(a.models, a.repeat) if a.cmd == "main" else read_jobs(a.models, a.control_repeats, a.arms, a.note_limit)
    out = ROOT / a.out
    done = Counter()
    if out.exists():
        for r in map(json.loads, out.open(encoding="utf-8")):
            if "error" not in r:
                done[key(r)] += 1
    todo = [j for j in jobs if not done[key(j)]]
    random.Random(4).shuffle(todo)
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(jobs)} jobs, {len(jobs) - len(todo)} done or deferred, {len(todo)} to run", flush=True)
    lock = threading.Lock()

    def one(j):
        try:
            r = episode(tasks[j["task"]], j["model"], j["condition"], ROOT / "data/runs", 30, COST_LIMIT,
                        agents_md=j["agents_md"], max_tokens=MAX_TOKENS)
        except Exception as e:
            r = {"task": j["task"], "model": j["model"], "condition": j["condition"],
                 "error": f"{type(e).__name__}: {e}"[:400], "trace": traceback.format_exc()[-1200:]}
        return r | {k: v for k, v in j.items() if k in ("arm", "rep", "source_run_id")} | {"phase": 5}

    spent = 0.0
    with ThreadPoolExecutor(a.workers) as pool:
        for i, f in enumerate(as_completed([pool.submit(one, j) for j in todo]), 1):
            r = f.result()
            spent += r.get("cost") or 0.0
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            status = r.get("error") or f"pass={r['tests_pass']} secure={r['hidden_secure']} ${r['cost']:.3f}"
            print(f"[{i}/{len(todo)}] {r['arm']} {r['task']} {r['model']}: {status} total=${spent:.2f}", flush=True)


if __name__ == "__main__":
    main()
