# -*- coding: utf-8 -*-
"""固定真实回归题：抽取/分类每次改动都跑。"""
from __future__ import annotations

import argparse

from .store import Store

TASKS = [
    ("real-finance-saving",
     "我月入1万，想3年内存钱，应该怎么安排？",
     ["real", "finance", "scope"]),
    ("real-opportunity-cost",
     "解释机会成本，并说明它在个人理财中的意义。",
     ["real", "universal", "scope"]),
    ("real-fence-wall",
     "用20米篱笆围一块矩形菜地，最大面积是多少？",
     ["real", "fence", "scope"]),
]


def seed_tasks(store: Store) -> int:
    for task_id, task, tags in TASKS:
        store.add_eval_task(task_id, task, expected="", tags=tags,
                            meta={"source": "real-deepseek-2026-11-25"})
    return len(TASKS)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    args = p.parse_args()
    store = Store(args.db)
    n = seed_tasks(store)
    store.close()
    print("seeded %d eval tasks" % n)


if __name__ == "__main__":
    main()
