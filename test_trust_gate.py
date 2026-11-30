# -*- coding: utf-8 -*-
"""来源信任门：防投毒。

防回滚只保证「别变旧」，管不住「自称更新」。版本号是对方自己声明的，
所以写入前必须再过两道：来源白名单 + 内容签名。
"""
import unittest

import demo_real_world as demo
from brain.contracts import VerificationResult
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.trust import TrustPolicy, sign
from brain.verify import KnowledgeRefresher

KEY = "test-key"


class _External:
    def __init__(self, version="2099-01", content="最新规范", source="hub",
                 signature=None, updated=True):
        self.version = version
        self.content = content
        self.source = source
        self.signature = (sign(content, version, KEY)
                          if signature is None else signature)
        self.updated = updated

    def verify(self, need, ref):
        return VerificationResult(
            self.updated, self.content, ref, 0.05, self.source,
            version=self.version, signature=self.signature)


def make_store():
    k = KnowledgeStore()
    k.ingest(KnowledgeDoc(
        doc_id="sop/a.md", section="chunk_01", text="旧规范",
        version="v1", doc_version="2021"))
    return k


def result(**kw):
    """policy.check() 吃的是 VerificationResult，不是外部源对象。"""
    return _External(**kw).verify("规范", "ref")


class TestPolicy(unittest.TestCase):
    def test_sign_roundtrip(self):
        s = sign("正文", "2024-11", KEY)
        self.assertEqual(len(s), 32)
        self.assertNotEqual(s, sign("正文", "2024-12", KEY))
        self.assertNotEqual(s, sign("正文改", "2024-11", KEY))

    def test_disabled_policy_passes_everything(self):
        p = TrustPolicy()
        self.assertFalse(p.enabled)
        ok, _ = p.check(result(source="anything", signature="乱写"))
        self.assertTrue(ok)

    def test_whitelist(self):
        p = TrustPolicy(sources=("local-file",))
        self.assertTrue(p.check(result(source="local-file"))[0])
        self.assertFalse(p.check(result(source="evil-hub"))[0])

    def test_empty_whitelist_blocks_all(self):
        p = TrustPolicy(sources=())
        self.assertFalse(p.check(result(source="local-file"))[0])

    def test_signature_required_when_key_set(self):
        p = TrustPolicy(signature_key=KEY)
        self.assertTrue(p.check(result(signature=sign(
            "最新规范", "2099-01", KEY)))[0])
        self.assertFalse(p.check(result(signature=""))[0])
        self.assertFalse(p.check(result(signature="deadbeef"))[0])


class TestRefresherWithPolicy(unittest.TestCase):
    def test_untrusted_source_cannot_write_even_if_newer(self):
        k = make_store()
        r = KnowledgeRefresher(
            _External(version="2099-01", source="evil-hub"),
            k, policy=TrustPolicy(sources=("hub",))).verify(
                "规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertIn("不在白名单", r.note)
        self.assertEqual(len(k.documents()), 1)

    def test_forged_signature_cannot_write(self):
        k = make_store()
        ext = _External(source="hub", signature="deadbeef")
        r = KnowledgeRefresher(
            ext, k, policy=TrustPolicy(sources=("hub",),
                                       signature_key=KEY)).verify(
            "规范", "sop/a.md#chunk_01")
        self.assertFalse(r.is_updated)
        self.assertIn("签名", r.note)
        self.assertEqual(len(k.documents()), 1)

    def test_trusted_and_signed_is_accepted(self):
        k = make_store()
        ext = _External(version="2099-01", source="hub")
        ref = KnowledgeRefresher(
            ext, k, policy=TrustPolicy(sources=("hub",),
                                       signature_key=KEY))
        r = ref.verify("规范", "sop/a.md#chunk_01")
        self.assertTrue(r.is_updated, r.note)
        self.assertEqual(ref.last_verdict, "accept")
        newest = [d for d in k.documents() if d.version == "v2"][0]
        self.assertEqual(newest.doc_version, "2099-01")

    def test_trust_check_runs_before_version_check(self):
        """来源不可信时，连版本比较都不该发生。"""
        k = make_store()
        ref = KnowledgeRefresher(
            _External(version="2099-01", source="evil-hub"),
            k, policy=TrustPolicy(sources=("hub",)))
        ref.verify("规范", "sop/a.md#chunk_01")
        self.assertIn("白名单", ref.last_reason)


class TestDemoVerifierSigns(unittest.TestCase):
    def test_local_verifier_signature_matches_policy(self):
        v = demo.LocalStandardVerifier(demo.STD_DIR, delay=0, key=demo.DEMO_KEY)
        r = v.verify("按现行应用安全规范判定等级", "x")
        p = TrustPolicy(sources=("local-file",),
                        signature_key=demo.DEMO_KEY)
        ok, why = p.check(r)
        self.assertTrue(ok, why)
        self.assertEqual(r.version, "2024-11")


if __name__ == "__main__":
    unittest.main(verbosity=2)

