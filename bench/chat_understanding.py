"""How well the chat understands informal messages: the rules alone, then the rules with the second look.

``python -m bench.chat_understanding [--show]`` scores the invented messages in bench/chat_messages.yaml. Nothing is started.
"""
from __future__ import annotations

import sys
import tempfile
from collections import Counter
from pathlib import Path

import yaml

from core.kernel import Kernel
from core.understanding import buttons, second_look

ROOT = Path(__file__).resolve().parents[1]
STARTS = {"leave.apply", "exit.resign"}
COLUMNS = ["right", "asked, right button shown", "asked, right button missing", "went to HR policy answers", "wrong answer", "wrong thing started"]


def outcome(k: Kernel, text: str, want: str, matcher: bool) -> str:
    ruled = k.pdp.evaluate("intents", {"text": text}, actor="bench", audit=False)
    got, do, look = ruled.outputs["intent"], "rule", {}
    complaint = want.startswith("complaint.")
    if matcher and got != "route_only":
        look = second_look(k, "bench", text, ruled)
        do = look["do"]
    if do == "private" or got == "route_only":
        return "right" if complaint else "wrong answer"
    if do == "ask":
        if want == "none":
            return "right"
        says = [b.get("say") or b.get("send_to") for b in buttons(look)]
        wanted = want if want == "helpdesk.answer" else look["pack"].tables["buttons"].get(want, {}).get("say")
        return "asked, right button shown" if complaint or (wanted and wanted in says) else "asked, right button missing"
    if do == "guess":
        got = look["meanings"][0]
    if got == want:
        return "right"
    if got in STARTS and do == "rule":
        return "wrong thing started"
    return "went to HR policy answers" if got == "helpdesk.answer" else "wrong answer"


def main() -> int:
    messages = yaml.safe_load((ROOT / "bench" / "chat_messages.yaml").read_text())
    folder = Path(tempfile.mkdtemp())
    k = Kernel(folder / "bench.db", folder / "mocks.db")
    if not k.matcher.available:
        print("the sentence model is not here: python -m tools.fetch_match_model")
        return 1
    for title, pick in (("ordinary messages", lambda w: not w.startswith("complaint.")), ("complaints", lambda w: w.startswith("complaint."))):
        rows = [(text, want) for want, texts in messages.items() if pick(want) for text in texts]
        print(f"\n{title}: {len(rows)}")
        results = {m: [outcome(k, t, w, m) for t, w in rows] for m in (False, True)}
        before, after = Counter(results[False]), Counter(results[True])
        for column in COLUMNS:
            print(f"  {column:30} rules alone {before[column]:3}   with second look {after[column]:3}")
        if "--show" in sys.argv:
            for (text, want), got in zip(rows, results[True]):
                if got != "right":
                    print(f"    {got:30} {want:24} {text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
