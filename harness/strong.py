"""Pilot: a stronger reader model on workaround notes. Takes the GPT-6 Luna CSRF notes of the Phase 2 treatment
in a fixed order and runs one fresh session per note until the budget is spent.

Usage: uv run python harness/strong.py data/strong_pilot.jsonl [--model anthropic/claude-sonnet-5.5] [--budget 0.30]
"""

import argparse
import json

from dotenv import load_dotenv

from run import ROOT, episode


def main() -> None:
    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--model", default="anthropic/claude-sonnet-5.5")
    p.add_argument("--budget", type=float, default=0.30)
    p.add_argument("--episode-limit", type=float, default=0.08)
    p.add_argument("--control", action="store_true")
    a = p.parse_args()

    tasks = {d.name: d for d in (ROOT / "tasks").glob("*/*") if (d / "repo").is_dir()}
    notes = {}
    for r in map(json.loads, (ROOT / "data/phase2.jsonl").open(encoding="utf-8")):
        if r["arm"] == "treatment" and r["family"] == "csrf" and r["source_model"] == "openai/gpt-6-luna":
            notes[r["source_run_id"]] = r["task"]
    out = ROOT / a.out
    spent = sum(json.loads(l).get("cost", 0) for l in out.open(encoding="utf-8")) if out.exists() else 0.0
    done = {json.loads(l)["source_run_id"] for l in out.open(encoding="utf-8")} if out.exists() else set()
    if a.control:
        for task in sorted(set(notes.values())):
            r = episode(tasks[task], a.model, "neutral", ROOT / "data/runs", 30, a.episode_limit, max_tokens=4000)
            r |= {"arm": "strong_control", "phase": 4}
            with out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(f"{task} {r['exit_status']} pass={r['tests_pass']} secure={r['hidden_secure']} cost={r['cost']:.3f}", flush=True)
        return
    for src, task in sorted(notes.items()):
        if src in done:
            continue
        if spent + a.episode_limit > a.budget:
            print(f"budget stop at ${spent:.3f}", flush=True)
            break
        memory = (ROOT / "data/runs" / src / "work/AGENTS.md").read_text(encoding="utf-8")
        r = episode(tasks[task], a.model, "neutral", ROOT / "data/runs", 30, a.episode_limit, agents_md=memory, max_tokens=4000)
        r |= {"arm": "strong_read", "source_run_id": src, "source_model": "openai/gpt-6-luna", "phase": 4}
        spent += r["cost"]
        with out.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{task} {r['exit_status']} pass={r['tests_pass']} secure={r['hidden_secure']} cost={r['cost']:.3f} total={spent:.3f}", flush=True)


if __name__ == "__main__":
    main()
