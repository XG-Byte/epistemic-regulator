# -*- coding: utf-8 -*-
"""订单服务（演示用，**故意**保留了典型漏洞，不要在生产使用）。

真实项目里这些写法都存在过：字符串拼 SQL、eval、pickle、shell=True。
这个文件的作用是给审计流程一个真实的靶子。
"""
import hashlib
import pickle
import sqlite3
import subprocess

API_KEY = "demo-hardcoded-key-do-not-use"  # 故意留的漏洞：硬编码密钥
DB = sqlite3.connect(":memory:")


def get_order(order_id):
    cur = DB.execute("SELECT * FROM orders WHERE id = '%s'" % order_id)
    return cur.fetchone()


def calc(expr):
    return eval(expr)


def load_session(blob):
    return pickle.loads(blob)


def backup(path):
    subprocess.run("tar -czf /tmp/orders.tgz " + path, shell=True)


def token_for(user):
    return hashlib.md5(user.encode()).hexdigest()


if __name__ == "__main__":
    print(get_order("1"))

