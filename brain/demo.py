# -*- coding: utf-8 -*-
"""外置大脑骨架演示。"""
from brain.core import ExternalBrain
from evoc_engine import Environment

FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


def main():
    b = ExternalBrain(":memory:", env=Environment(max_asks=1, lambda_h=0.1,
                                                  max_samples=2))
    b.remember_fact("用户偏好：答案要注明假设")
    b.remember_rule("围菜地默认四面，靠墙时答案不同")
    print("记忆检索：")
    for h in b.memory.search(FENCE, k=3):
        print("  [%s] %s" % (h["kind"], h["text"]))

    out = b.think(FENCE)
    print("\n[%s] %s" % (out.kind, out.text))
    print("roots:", out.roots)
    print("evidence:", out.evidence)
    b.close()

    print("\n--- λ_h=0.9，问人很贵 ---")
    b2 = ExternalBrain(":memory:", env=Environment(max_asks=1, lambda_h=0.9,
                                                   max_samples=2))
    out2 = b2.think(FENCE)
    print("[%s] %s" % (out2.kind, out2.text))
    b2.close()


if __name__ == "__main__":
    main()
