# -*- coding: utf-8 -*-
"""第 2 段扫描：自定义格式 / 绝对路径 / 本机用户名 / 内网 IP。

TruffleHog 只认已知厂商的精确格式（OpenAI 48 位、Stripe 下划线、GitHub 的
ghp_ 前缀）。我们自己造的 sk-live-<随机串>、内部 token 它一律看不见——
而开源前最怕的恰恰是这种「自己发明的凭证」。

白名单唯一来源：仓库根的 .secretsignore（见 tools/secretsignore.py）。
退出码：0 = 通过，1 = 有命中（CI 里即 job 失败）。
"""
from __future__ import annotations

import os
import re
import sys

import secretsignore

RULES = [
    ("API_KEY", re.compile(
        r"""[A-Za-z0-9_\-]{0,8}[_-]?(?:api[_-]?key|token|secret)["']?\s*[=:]\s*"""
        r"""["'][^"']{8,}["']""", re.I)),
    ("KEY_SHAPE", re.compile(
        r"\b(?:sk-[A-Za-z0-9_\-]{12,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")),
    ("WIN_PATH", re.compile(r"[A-Za-z]:\\[A-Za-z\u4e00-\u9fa5]")),
    ("POSIX_HOME", re.compile(r"/(?:Users|home)/[A-Za-z0-9_.\-]+")),
    ("LOCAL_USER", re.compile(r"(?i)\bAdministrator\b")),
    ("PRIVATE_IP", re.compile(
        r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")),
]

EXTS = {".py", ".md", ".json", ".txt", ".yml", ".yaml", ".cfg", ".ini",
        ".toml", ".ps1", ".sh", ".js", ".env"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "repos", "edge-profile",
             "_attic", ".venv", "venv"}
MAX_BYTES = 2_000_000


def scan(root: str = ".") -> tuple[int, list[str]]:
    matchers = secretsignore.load(os.path.join(root, ".secretsignore"))
    lines_out = []
    hits = 0
    for dp, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            if os.path.splitext(name)[1].lower() not in EXTS:
                continue
            path = os.path.join(dp, name)
            try:
                if os.path.getsize(path) > MAX_BYTES:
                    continue
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    content = fh.readlines()
            except OSError:
                continue
            for i, line in enumerate(content, 1):
                if secretsignore.allowed(line, matchers):
                    continue
                for kind, rx in RULES:
                    if rx.search(line):
                        hits += 1
                        lines_out.append(
                            "::error file=%s,line=%d::%s -> %s"
                            % (path, i, kind, line.strip()[:90]))
                        break
    return hits, lines_out


def main(argv=None) -> int:
    root = sys.argv[1] if len(argv or sys.argv) > 1 else "."
    literals, regexes = secretsignore.load(
        os.path.join(root, ".secretsignore"))
    print("[secrets] 白名单：.secretsignore "
          "(%d 条字面量 / %d 条正则)" % (len(literals), len(regexes)))
    hits, out = scan(root)
    for line in out:
        print(line)
    if hits:
        print("\n[secrets] 发现 %d 处可疑内容，拒绝合并。" % hits)
        print("[secrets] 若是无害假值，请登记到 .secretsignore 并说明用途。")
        return 1
    print("[secrets] 自定义格式与本地路径检查通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
