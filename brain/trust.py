# -*- coding: utf-8 -*-
"""来源信任门：防回滚只管「别变旧」，这里管「别被投毒」。

两道检查，都在**写入知识库之前**：

1. **来源白名单** —— 谁能写。版本号是外部源自己声明的，一个不可信源
   完全可以自称 2099 版；白名单是唯一不依赖对方自觉的约束。
2. **内容签名** —— 写进来的就是它签的。签名覆盖 (版本, 正文)，
   任何一处被改都会对不上。

demo 里「发信方与收信方共享密钥」只是把**管道**演示出来；
生产环境应当是发布方私钥签名、消费方公钥验签（或走 mTLS + 内部 CA）。
"""
from __future__ import annotations

import hashlib
import hmac


def sign(content: str, version: str, key: str) -> str:
    """对 (版本, 正文) 做 HMAC-SHA256，取前 32 位十六进制。"""
    if not key:
        return ""
    msg = ("%s\n%s" % (version or "", content or "")).encode("utf-8")
    return hmac.new(key.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:32]


class TrustPolicy:
    """可配置的写入准入策略。缺省不启用 = 保持旧行为。"""

    def __init__(self, sources=None, signature_key: str = ""):
        # sources=None 表示不限制来源；传空列表则是「谁都不许写」
        self.sources = None if sources is None else set(sources)
        self.signature_key = signature_key or ""

    @property
    def enabled(self) -> bool:
        return self.sources is not None or bool(self.signature_key)

    def check(self, result) -> tuple[bool, str]:
        """返回 (是否放行, 拒绝理由)。"""
        if self.sources is not None:
            source = str(getattr(result, "source", "") or "")
            if source not in self.sources:
                return False, ("来源「%s」不在白名单，拒绝写入"
                               % (source or "未知"))
        if self.signature_key:
            got = str(getattr(result, "signature", "") or "")
            if not got:
                return False, "缺少来源签名，拒绝写入"
            want = sign(getattr(result, "new_content", ""),
                        getattr(result, "version", ""), self.signature_key)
            if not hmac.compare_digest(got, want):
                return False, "签名校验失败：内容或版本与签名不符"
        return True, ""
