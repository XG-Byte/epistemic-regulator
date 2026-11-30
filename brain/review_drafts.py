# -*- coding: utf-8 -*-
"""审核 draft 知识：逐条 a/r/s。

运行：
    python -m brain.review_drafts --db brain_knowledge.db
"""
from __future__ import annotations

import argparse
import json

from .store import Store


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge.db")
    args = p.parse_args()

    store = Store(args.db)
    items = store.drafts()
    items.sort(key=lambda x: (x.get("source") or "", x.get("ts") or 0))

    print("共 %d 条 draft\n" % len(items))
    approved = rejected = skipped = 0
    for i, item in enumerate(items, 1):
        meta = json.loads(item.get("meta") or "{}")
        print("-" * 70)
        print("[%d/%d] %s  confidence=%.2f" % (
            i, len(items), item.get("kind", "fact"), item.get("confidence", 0)))
        print("内容： %s" % item.get("text", ""))
        print("原文： %s" % meta.get("quote", ""))
        print("来源： %s" % item.get("source", ""))
        try:
            ans = input("[a]pprove [r]eject [s]kip [q]uit > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n退出。")
            break
        if ans == "a":
            store.set_status(item["table"], item["id"], "approved")
            approved += 1
        elif ans == "r":
            store.set_status(item["table"], item["id"], "rejected")
            rejected += 1
        elif ans == "q":
            break
        else:
            skipped += 1

    print("\n完成：approved=%d  rejected=%d  skipped=%d" % (
        approved, rejected, skipped))
    store.close()


if __name__ == "__main__":
    main()
