# -*- coding: utf-8 -*-
"""冷启动摄取：遍历 infodyn/*.md，按 Markdown 标题分块，写入 draft 知识库。

运行：
    $env:DEEPSEEK_API_KEY="..."
    python -m brain.run_ingest --db brain_knowledge.db
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path

from .dualstore import KnowledgeStore
from .ingest import Ingestor
from .llm import DeepSeekLLM
from .metacognition import MetaCognition
from .store import Store

ROOT = Path(__file__).resolve().parent.parent

CORE_FILES = [
    "EVOC_ENGINE_SPEC.md",
    "MEMORY_DESIGN.md",
    "KNOWLEDGE_BASE_CONTENT.md",
    "EXTERNAL_BRAIN_ARCHITECTURE.md",
    "SELF_LEARNING_ARCHITECTURE.md",
    "METACOGNITION_LAYER.md",
]


def chunk_markdown(text: str, max_chars: int = 4000) -> list[str]:
    """按 # / ## 切块；不切代码块；超长块在空行处再切。"""
    lines = text.splitlines()
    sections: list[str] = []
    cur: list[str] = []
    in_code = False

    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
        is_heading = (not in_code) and re.match(r"^#{1,2}\s+", line) is not None
        if is_heading and cur:
            sections.append("\n".join(cur).strip())
            cur = []
        cur.append(line)
    if cur:
        sections.append("\n".join(cur).strip())

    out: list[str] = []
    packed: list[str] = []
    buf = ""
    for sec in sections:
        if buf and len(buf) + len(sec) + 2 > max_chars:
            packed.append(buf)
            buf = sec
        else:
            buf = sec if not buf else buf + "\n\n" + sec
    if buf:
        packed.append(buf)

    for sec in packed:
        if len(sec) <= max_chars:
            out.append(sec)
        else:
            out.extend(_split_oversize(sec, max_chars))
    return [s for s in out if s.strip()]


def _split_oversize(text: str, max_chars: int) -> list[str]:
    lines = text.splitlines()
    parts: list[str] = []
    cur: list[str] = []
    size = 0
    in_code = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
        if (not in_code and not line.strip() and size > max_chars // 2):
            parts.append("\n".join(cur).strip())
            cur = []
            size = 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        parts.append("\n".join(cur).strip())
    return parts


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge.db",
                   help="运行账本（日志/审计），与知识库分开")
    p.add_argument("--knowledge-db", default="knowledge.db",
                   help="知识库文件路径；doc_id 由源文件路径提供")
    p.add_argument("--version", default="v1",
                   help="文档版本号；内容有修订时换一个，旧版本保留不覆盖")
    p.add_argument("--authority", type=int, default=3,
                   help="权威等级 1-5，冲突时按它裁决")
    p.add_argument("--max-chars", type=int, default=6000)
    p.add_argument("--max-claims", type=int, default=8,
                   help="每块最多抽取条数；调小可减少碎知识")
    p.add_argument("--recursive", action="store_true",
                   help="递归子目录，但排除 repos/edge-profile 等第三方目录")
    p.add_argument("--all", action="store_true",
                   help="摄取顶层全部 .md（默认只摄取 CORE_FILES）")
    args = p.parse_args()

    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY")
        return

    store = Store(args.db)
    knowledge = KnowledgeStore(args.knowledge_db)
    meta = MetaCognition(store)
    ing = Ingestor(store, DeepSeekLLM(meta=meta), meta=meta,
                   knowledge=knowledge)

    if args.recursive:
        skip = {"repos", "edge-profile", ".git", "__pycache__"}
        files = [f for f in ROOT.rglob("*.md")
                 if not (set(f.relative_to(ROOT).parts) & skip)]
    elif args.all:
        files = sorted(ROOT.glob("*.md"))
    else:
        files = [ROOT / name for name in CORE_FILES if (ROOT / name).exists()]
    files.sort()
    total = Counter()
    dropped = 0
    duplicates = 0
    samples = []

    for f in files:
        rel = f.relative_to(ROOT).as_posix()      # doc_id = 源文件路径
        text = f.read_text(encoding="utf-8")
        chunks = chunk_markdown(text, args.max_chars)
        file_claims = 0
        for i, chunk in enumerate(chunks, 1):
            claims = ing.ingest(rel, chunk, chunk_index=i,
                                version=args.version,
                                authority=args.authority,
                                max_claims=args.max_claims)
            file_claims += len(claims)
            dropped += ing.last_dropped
            duplicates += ing.last_duplicate
            for c in claims:
                total[c.kind] += 1
                if len(samples) < 8:
                    samples.append({
                        "text": c.text, "kind": c.kind, "source": c.source,
                        "anchor": c.anchor,
                        "quote": c.quote[:60], "confidence": c.confidence,
                    })
        print("%-50s chunks=%2d claims=%2d" % (rel, len(chunks), file_claims))

    report = {
        "files": len(files),
        "claims": sum(total.values()),
        "kinds": dict(total),
        "dropped_no_quote": dropped,
        "duplicates": duplicates,
        "db": args.db,
        "knowledge_db": args.knowledge_db,
        "knowledge": len(knowledge),
        "facts": len(store.all_facts()),
        "rules": len(store.all_rules()),
        "samples": samples,
    }
    Path("out").mkdir(exist_ok=True)
    Path("out/ingest_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    knowledge.close()
    store.close()


if __name__ == "__main__":
    main()
