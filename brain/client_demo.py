# -*- coding: utf-8 -*-
"""客户端闭环：think → ask → feedback → answer。

先启动服务：
    python -m brain.server --real --port 8765 --samples 2 --lambda-h 0.4
再运行：
    python -m brain.client_demo
"""
from __future__ import annotations

import argparse
import os
import sys

from brain.client import BrainClient

try:
    from rich.console import Console
    from rich.panel import Panel

    console = Console()
except ImportError:
    console = None


def show(text: str, title: str = "需要确认") -> None:
    if console is not None:
        console.print(Panel(text, title=title, border_style="cyan"))
    else:
        print("\n" + "=" * 60)
        print(title)
        print("-" * 60)
        print(text)
        print("=" * 60)


def choose_options(choice: dict) -> str:
    opts = choice.get("options") or []
    if not opts:
        return input("请输入你的回答: ").strip()
    print("\n" + choice.get("question", ""))
    for i, opt in enumerate(opts, 1):
        print("  %d) %s" % (i, opt))
    while True:
        raw = input("选择 1-%d: " % len(opts)).strip()
        if raw.isdigit() and 1 <= int(raw) <= len(opts):
            return opts[int(raw) - 1]
        print("无效输入，请重试。")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default=os.getenv("BRAIN_URL",
                                               "http://127.0.0.1:8765"))
    args = p.parse_args()
    client = BrainClient(args.base)
    task = input("问题: ").strip()
    if not task:
        print("问题不能为空。")
        return

    task_id = None
    for _ in range(6):
        out = client.think(task, task_id)
        task_id = out.get("task_id") or task_id
        kind = out.get("kind")

        if kind == "answer":
            print("\n最终答案：")
            print(out.get("text", ""))
            rating = input("给这个答案打分 1-5（回车跳过）: ").strip()
            if rating.isdigit():
                score = (max(1, min(5, int(rating))) - 1) / 4
                client.feedback(task_id, "rating", "", score=score)
            return

        show(out.get("text", ""), "需要确认")
        choices = out.get("choices") or []
        if not choices:
            answer = input("你的回答: ").strip()
            client.feedback(task_id, "free_text", answer)
            continue

        selections = []
        for ch in choices:
            selections.append((ch.get("constraint_id", ""),
                               choose_options(ch)))
        for cid, opt in selections:
            client.feedback(task_id, cid, opt)

    print("超过最大轮数，退出。")
    sys.exit(1)


if __name__ == "__main__":
    main()
