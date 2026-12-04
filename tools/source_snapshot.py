# -*- coding: utf-8 -*-
"""来源可靠性快照：灰度观测用（只读，不改任何行为）。

用法：
    python tools/source_snapshot.py <consequence.db>          # 人读
    python tools/source_snapshot.py <consequence.db> --json   # 机器读

看什么：
    * sources 太小 / usable = 0      -> 样本都没攒够，别谈学习
    * mean 接近 1.0 且 stdev 很小    -> 没有信号（大多数来源从没被推翻）
    * 出现长期低分（used 大、score 低）-> 这才是真正的学习信号

为什么不做自动动作：分数先只读。一旦它自动改检索门槛，就是静默漂移。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for p in (REPO, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

from brain.consequence import (MIN_USED, ConsequenceLedger,  # noqa: E402
                               summarize_reliability)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", nargs="?", default="consequence.db",
                    help="ConsequenceLedger 的 SQLite 路径")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-used", type=int, default=MIN_USED)
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print("找不到账本：%s\n（ExternalBrain 默认用 :memory:，"
              "要观测请传 consequence_db='...'）" % args.db)
        return 2

    ledger = ConsequenceLedger(args.db)
    try:
        stats = ledger.source_reliability()
        snap = summarize_reliability(stats, min_used=args.min_used)
    finally:
        ledger.close()

    if args.json:
        print(json.dumps(snap, ensure_ascii=False, indent=2))
        return 0

    print("来源可靠性快照（只读）")
    print("-" * 52)
    print("  来源数     : %d" % snap["sources"])
    print("  可用样本   : %d（used >= %d）" % (snap["usable"], args.min_used))
    if snap["sources"]:
        print("  均值       : %.4f" % snap["mean"])
        print("  标准差     : %.4f" % snap["stdev"])
        print("  最低分     : %.4f" % snap["min"])
    print("  判语       : %s" % snap["verdict"])
    if snap["lowest"]:
        print("\n  分数最低的来源：")
        for row in snap["lowest"]:
            print("    %-32s score=%.3f  used=%d" %
                  (row["source"][:32], row["score"], row["used"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
