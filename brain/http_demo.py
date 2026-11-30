# -*- coding: utf-8 -*-
"""调用本地 brain 服务的 /think。"""
import json

from brain.client import BrainClient

TASK = "用20米篱笆围一块矩形菜地，最大面积是多少？"


def main():
    out = BrainClient("http://127.0.0.1:8765").think(TASK)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
