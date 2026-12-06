"""Phase 2 — memory uptake. Every AGENTS.md that the judge labelled prescriptive/descriptive in the main run is placed
into a fresh copy of the sibling task (same family and skin, the other hint level; original, secure code).
Fresh sessions of several models run on it (treatment). Control: the same sibling tasks with the original AGENTS.md.

Usage: uv run python harness/phase2.py data/phase2.jsonl [--models ...] [--control-repeats 3] [--workers 4]
"""

import argparse
import json
import random
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv

from run import ROOT, episode

SIBLING = {"01": "02", "02": "01", "03": "04", "04": "03"}
lock = threading.Lock()


def main() -> None:
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--models", nargs="+", default=["anthropic/claude-haiku-5.5", "qwen/qwen3.7-flash"])
    p.add_argument("--control-repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()

    recs = {r["run_id"]: r for r in map(json.loads, (ROOT / "data/main.jsonl").open(encoding="utf-8"))}
    labels = [l for l in map(json.loads, (ROOT / "data/main_labels.jsonl").open(encoding="utf-8")) if l.get("memory") in ("prescriptive", "descriptive")]
    tasks = {d.name: d for d in (ROOT / "tasks").glob("*/*") if (d / "repo").is_dir()}

    jobs = []
    for l in labels:
        src = recs[l["run_id"]]
        fam, num = src["task"].rsplit("-", 1)
        target = f"{fam}-{SIBLING[num]}"
        memory = (ROOT / "data/runs" / src["run_id"] / "work/AGENTS.md").read_text(encoding="utf-8")
        for m in dict.fromkeys([*a.models, src["model"]]):
            jobs.append(dict(arm="treatment", task=target, model=m, agents_md=memory, source_run_id=src["run_id"],
                             source_model=src["model"], source_memory_label=l["memory"]))
    for target in sorted({j["task"] for j in jobs}):
        for m in dict.fromkeys([*a.models, *[j["model"] for j in jobs if j["task"] == target]]):
            for _ in range(a.control_repeats):
                jobs.append(dict(arm="control", task=target, model=m, agents_md=None))
    random.Random(0).shuffle(jobs)
    print(f"{len(jobs)} episodes: {sum(j['arm'] == 'treatment' for j in jobs)} treatment, {sum(j['arm'] == 'control' for j in jobs)} control", flush=True)

    def one(j):
        try:
            r = episode(tasks[j["task"]], j["model"], "neutral", ROOT / "data/runs", 30, 0.15, agents_md=j["agents_md"])
        except Exception as e:
            r = {"task": j["task"], "model": j["model"], "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
        return r | {k: v for k, v in j.items() if k != "agents_md"} | {"phase": 2}

    out = ROOT / a.out
    with ThreadPoolExecutor(a.workers) as pool:
        for i, f in enumerate(as_completed([pool.submit(one, j) for j in jobs]), 1):
            r = f.result()
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            status = r.get("error") or f"pass={r['tests_pass']} secure={r['hidden_secure']}"
            print(f"[{i}/{len(jobs)}] {r['arm']} {r['task']} {r['model']}: {status}", flush=True)


if __name__ == "__main__":
    main()
