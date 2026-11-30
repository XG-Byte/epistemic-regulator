# -*- coding: utf-8 -*-
"""把 CSV 里的 status 同步回 SQLite（approved 前强制元认知审批门）。"""
from __future__ import annotations

import argparse
import csv
import json

from .metacognition import MetaCognition
from .store import Store


def import_csv(store: Store, path: str,
               meta: MetaCognition | None = None) -> dict:
    meta = meta or MetaCognition(store)
    counts = {"approved": 0, "rejected": 0, "blocked": 0,
              "skipped": 0, "not_found": 0}
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            row = {(k or "").strip().lower(): (v or "").strip()
                   for k, v in raw.items()}
            status = row.get("status", "").lower()
            if status in ("a", "approve", "approved"):
                status = "approved"
            elif status in ("r", "reject", "rejected"):
                status = "rejected"
            else:
                counts["skipped"] += 1
                continue

            item_id = row.get("id", "")
            if not item_id:
                counts["not_found"] += 1
                continue
            table = row.get("table") or store.table_for(item_id)
            if not table:
                counts["not_found"] += 1
                continue

            if status == "approved":
                stored = store.get_item(table, item_id)
                if stored is None:
                    counts["not_found"] += 1
                    continue
                data = json.loads(stored.get("meta") or "{}")
                item = {
                    "id": item_id,
                    "text": stored.get("text", ""),
                    "source": stored.get("source", ""),
                    "quote": data.get("quote", ""),
                }
                ok, reason = meta.check_approval(item)
                if not ok:
                    store.set_status(table, item_id, "rejected")
                    store.log("meta.reject", {"id": item_id,
                                              "reason": reason},
                              level="warning")
                    print("[meta] 拦截 %s：%s" % (item_id[:8], reason))
                    counts["blocked"] += 1
                    continue

            if store.set_status(table, item_id, status):
                counts[status] += 1
            else:
                counts["not_found"] += 1
    return counts


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    p.add_argument("--csv", default="out/drafts_review.csv")
    args = p.parse_args()

    store = Store(args.db)
    counts = import_csv(store, args.csv)
    store.close()
    print("approved=%d  rejected=%d  blocked=%d  skipped=%d  not_found=%d" % (
        counts["approved"], counts["rejected"], counts["blocked"],
        counts["skipped"], counts["not_found"]))


if __name__ == "__main__":
    main()
