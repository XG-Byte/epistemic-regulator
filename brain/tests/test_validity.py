# -*- coding: utf-8 -*-
"""知识时效过滤测试。"""
import time
import unittest

from brain.gateway import DomainGateway
from brain.store import Store


class TestValidity(unittest.TestCase):
    def test_expired_and_future_hidden(self):
        store = Store(":memory:")
        now = time.time()
        store.add_fact("过期的知识", valid_to=now - 10,
                       meta={"status": "approved"})
        store.add_fact("未来的知识", valid_from=now + 10,
                       meta={"status": "approved"})
        store.add_fact("当前的知识", meta={"status": "approved"})
        hits = DomainGateway(store).search_knowledge("知识")
        texts = {h["text"] for h in hits}
        self.assertIn("当前的知识", texts)
        self.assertNotIn("过期的知识", texts)
        self.assertNotIn("未来的知识", texts)
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
