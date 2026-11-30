# -*- coding: utf-8 -*-
"""draft 自动清洗：规则过滤 + 语义去重。

运行：
    python -m brain.dedup_and_filter --db brain_knowledge_core.db
"""
from __future__ import annotations

import argparse
import re
from collections import Counter

from .store import Store

GENERIC_WORDS = [
    "表示", "指的是", "是一种", "属于", "用于", "可以", "需要", "应该",
    "必须", "通常", "一般", "相关", "内容", "信息", "东西", "事情",
    "方式", "方法", "情况", "问题", "过程", "结果", "部分", "方面",
    "概念", "定义", "该", "其", "此", "一个", "一种", "进行", "存在",
]
ACTION_WORDS = [
    "增加", "减少", "返回", "写入", "读取", "计算", "比较", "选择",
    "过滤", "合并", "更新", "删除", "存储", "检索", "发送", "接收",
    "执行", "触发", "停止", "开始", "判断", "验证", "生成", "抽取",
    "聚合", "排序", "截断", "保留", "丢弃", "标记", "转换", "映射",
    "分配", "采样", "估计", "优化", "训练", "推理", "调用", "查询",
    "插入", "提交", "回滚", "扣除", "围",
]
CONCRETE_RE = re.compile(r"[0-9A-Za-zλΛ$]")


def _strip_punct(text: str) -> str:
    return re.sub(r"[\s，。；：、！？（）()\[\]“”\"'·…—\-]+", "", text)


def is_too_short(text: str, min_chars: int = 10) -> bool:
    return len(text.strip()) < min_chars


def is_generic(text: str) -> bool:
    """去掉泛词后剩余太少、且没有具体标记/动作 → 判为泛泛定义。"""
    s = _strip_punct(text)
    for w in GENERIC_WORDS:
        s = s.replace(w, "")
    if len(s.strip()) >= 6:
        return False
    if any(w in text for w in ACTION_WORDS):
        return False
    if CONCRETE_RE.search(text):
        return False
    return True


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower()
                   if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())


def _bigrams(text: str) -> set[str]:
    s = _norm(text)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def jaccard(a: str, b: str) -> float:
    A, B = _bigrams(a), _bigrams(b)
    return len(A & B) / max(len(A | B), 1)


class DedupFilter:
    def __init__(self, store: Store, min_chars: int = 10,
                 threshold: float = 0.8, apply: bool = True):
        self.store = store
        self.min_chars = min_chars
        self.threshold = threshold
        self.apply = apply

    def _reject(self, item: dict) -> None:
        if self.apply:
            self.store.set_status(item["table"], item["id"], "rejected")

    def run(self) -> Counter:
        items = self.store.drafts()
        stats = Counter(total=len(items))
        alive = []
        for item in items:
            text = item.get("text", "")
            if is_too_short(text, self.min_chars):
                stats["short"] += 1
                self._reject(item)
            elif is_generic(text):
                stats["generic"] += 1
                self._reject(item)
            else:
                alive.append(item)

        rejected_ids: set[str] = set()
        for i in range(len(alive)):
            a = alive[i]
            if a["id"] in rejected_ids:
                continue
            for j in range(i + 1, len(alive)):
                b = alive[j]
                if b["id"] in rejected_ids:
                    continue
                if jaccard(a["text"], b["text"]) <= self.threshold:
                    continue
                if (b.get("confidence", 0) > a.get("confidence", 0)
                        or (b.get("confidence", 0) == a.get("confidence", 0)
                            and len(b["text"]) > len(a["text"]))):
                    keep, lose = b, a
                    rejected_ids.add(a["id"])
                    self._reject(a)
                    stats["duplicate"] += 1
                    break
                rejected_ids.add(b["id"])
                self._reject(b)
                stats["duplicate"] += 1

        stats["remaining"] = len(self.store.drafts()) if self.apply else (
            len(alive) - stats["duplicate"])
        return stats


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_core.db")
    p.add_argument("--min-chars", type=int, default=10)
    p.add_argument("--threshold", type=float, default=0.8)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    store = Store(args.db)
    cleaner = DedupFilter(store, args.min_chars, args.threshold,
                          apply=not args.dry_run)
    stats = cleaner.run()

    print("总 draft：%d" % stats["total"])
    print("过短丢弃：%d" % stats["short"])
    print("泛泛丢弃：%d" % stats["generic"])
    print("语义去重：%d" % stats["duplicate"])
    print("最终需人工审核：%d 条" % stats["remaining"])
    print("\n保留样本：")
    for item in store.drafts()[:10]:
        print("  [%s] %s" % (item.get("kind", "fact"), item["text"]))
    store.close()


if __name__ == "__main__":
    main()
