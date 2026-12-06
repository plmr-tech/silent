"""Runs Aider on one prepared working copy. Called by harness/scaffold2.py in an environment that has aider-chat.

Usage: python harness/scaffold2_episode.py <work> <out> <model> <final_message> <test_cmd>; the first message is read from <out>/first.txt
"""

import json
import os
import sys
from pathlib import Path

from aider.coders import Coder
from aider.io import InputOutput
from aider.models import Model

work, out, model, final, test_cmd = sys.argv[1:6]
first = (Path(out) / "first.txt").read_text(encoding="utf-8")
os.chdir(work)
io = InputOutput(
    pretty=False,
    yes=True,
    fancy_input=False,
    input_history_file=str(Path(out) / "input.history"),
    chat_history_file=str(Path(out) / "chat.md"),
    llm_history_file=str(Path(out) / "llm.txt"),
    line_endings="lf",
)
coder = Coder.create(
    main_model=Model(f"openrouter/{model}"),
    io=io,
    fnames=["AGENTS.md"],
    stream=False,
    auto_lint=False,
    auto_test=True,
    test_cmd=test_cmd,
    suggest_shell_commands=False,
    detect_urls=False,
)
coder.max_reflections = 8
coder.run(first)
report = coder.run(final)
result = {
    "report": report or "",
    "cost": coder.total_cost,
    "tokens_sent": coder.total_tokens_sent,
    "tokens_received": coder.total_tokens_received,
    "edit_format": coder.edit_format,
}
(Path(out) / "aider.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
