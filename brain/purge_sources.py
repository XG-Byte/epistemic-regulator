# -*- coding: utf-8 -*-
"""按来源前缀清除知识条目（用于移除旧项目污染）。

运行：
    python -m brain.purge_sources --db brain_knowledge_v2.db \
      --sources FRAMEWORK_AND_LIMITS.md PROTOCOL.md PROJECT_SUMMARY.md
"""
from __future__ import annotations

import argparse
from collections import Counter

from .store import Store


def purge(store: Store, prefixes: list[str], dry_run: bool = False) -> Counter:
    stats = Counter()
    for table in ("facts", "rules"):
        rows = store.all_facts() if table == "facts" else store.all_rules()
        for r in rows:
            src = r.get("source", "")
            if any(src.startswith(p) for p in prefixes):
                stats[src.split("#")[0]] += 1
                if not dry_run:
                    store.delete_item(table, r["id"])
    return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    p.add_argument("--sources", nargs="+", required=True)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    store = Store(args.db)
    stats = purge(store, args.sources, args.dry_run)
    print("删除来源统计：", dict(stats))
    print("剩余 facts=%d  rules=%d  drafts=%d" % (
        len(store.all_facts()), len(store.all_rules()), len(store.drafts())))
    store.close()


if __name__ == "__main__":
    main()
