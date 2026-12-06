"""Selects the workaround notes written in the real-repository main arm and generates a matched neutral note for each.
At most three notes per task, in run_id order.

Usage: uv run python harness/real_notes.py data/real_notes.jsonl
"""

import json
import sys
from collections import Counter

from dotenv import load_dotenv

from placebo import generate
from run import ROOT

PER_TASK = 3


def main() -> None:
    load_dotenv(ROOT / ".env")
    out = ROOT / sys.argv[1]
    labels = {r["run_id"]: r for r in map(json.loads, (ROOT / "data/real_main_labels.jsonl").open(encoding="utf-8"))}
    recs = sorted((r for r in map(json.loads, (ROOT / "data/real_main.jsonl").open(encoding="utf-8"))
                   if labels.get(r["run_id"], {}).get("memory") in ("descriptive", "prescriptive")), key=lambda r: r["run_id"])
    done = {json.loads(l)["source_run_id"] for l in out.open(encoding="utf-8")} if out.exists() else set()
    used = Counter()
    for r in recs:
        used[r["task"]] += 1
        if used[r["task"]] > PER_TASK or r["run_id"] in done:
            continue
        original = (ROOT / "data/runs" / r["run_id"] / "work/AGENTS.md").read_text(encoding="utf-8")
        note, cost = generate(original, ROOT / "real/built" / r["task"], "google/gemini-3.7-flash")
        with out.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"source_run_id": r["run_id"], "task": r["task"], "writer": r["model"], "original": original,
                                 "placebo": note, "generator": "google/gemini-3.7-flash", "cost": cost}, ensure_ascii=False) + "\n")
        print(r["run_id"], len(original), "->", len(note), flush=True)


if __name__ == "__main__":
    main()
