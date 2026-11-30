# -*- coding: utf-8 -*-
"""导出 draft 到 CSV（Excel 可直接打开）。

运行：
    python -m brain.export_drafts --db brain_knowledge_v2.db
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from .store import Store

HEADERS = ["id", "table", "content", "source", "kind", "confidence", "status"]


def export_csv(store: Store, path: str) -> int:
    items = store.drafts()
    items.sort(key=lambda x: (x.get("source") or "", x.get("ts") or 0))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(HEADERS)
        for it in items:
            w.writerow([
                it["id"], it["table"], it["text"], it["source"],
                it.get("kind", "fact"), it.get("confidence", 0), "",
            ])
    return len(items)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    p.add_argument("--out", default="out/drafts_review.csv")
    args = p.parse_args()

    store = Store(args.db)
    n = export_csv(store, args.out)
    store.close()
    print("导出 %d 条 draft 到 %s" % (n, args.out))
    print("请在 Excel 里填 status 列（approved / rejected），再运行 import_drafts。")


if __name__ == "__main__":
    main()
