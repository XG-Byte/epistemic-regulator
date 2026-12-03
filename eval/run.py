# -*- coding: utf-8 -*-
"""跑评测矩阵：严重度 × 对照臂 × N 个任务 → eval/out/metrics.csv

用法：
    python eval/run.py                 # 默认 100 个任务/格
    python eval/run.py --tasks 300
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for p in (HERE, REPO):
    if p not in sys.path:
        sys.path.insert(0, p)

import arms  # noqa: E402
import tasks  # noqa: E402

SEVERITIES = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
ARMS = ("ours", "repair_scalar", "no_repair", "scalar_rag")
OUT_DIR = os.path.join(HERE, "out")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=100, help="每格任务数")
    ap.add_argument("--seed", type=int, default=20261201)
    args = ap.parse_args()

    rows = []
    for sev in SEVERITIES:
        rng = random.Random(args.seed + int(sev * 100))
        # 同一批任务跑所有臂 —— 否则差异可能来自任务难度而不是机制
        specs = [tasks.make_task(rng, "s%d_t%d" % (int(sev * 100), i), sev)
                 for i in range(args.tasks)]
        for arm in ARMS:
            agg = {"covered": 0, "fabricated": 0, "unknown": 0, "cost": 0.0, "total": 0}
            for spec in specs:
                r = arms.run_arm(arm, spec)
                for f in ("covered", "fabricated", "unknown", "total"):
                    agg[f] += r[f]
                agg["cost"] += r["cost"]
            n = len(specs)
            tot = agg["total"] or 1
            cov = agg["covered"] / tot
            cost = agg["cost"] / n
            rows.append({
                "severity": sev,
                "arm": arm,
                "coverage": round(cov, 4),
                "fabrication": round(agg["fabricated"] / tot, 4),
                "unknown": round(agg["unknown"] / tot, 4),
                "cost_per_task": round(cost, 4),
                # 每覆盖一个「有证据支撑的」need 要花多少 —— 比总成本更公平
                "cost_per_covered": round(cost / cov, 4) if cov > 0 else "",
                "tasks": n,
            })
            print("sev=%.1f %-11s coverage=%.3f fabrication=%.3f unknown=%.3f cost=%.3f"
                  % (sev, arm, rows[-1]["coverage"], rows[-1]["fabrication"],
                     rows[-1]["unknown"], rows[-1]["cost_per_task"]))

    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "metrics.csv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("\n写入", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
