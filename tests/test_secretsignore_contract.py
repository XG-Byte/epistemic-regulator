# -*- coding: utf-8 -*-
"""`.secretsignore` 的契约测试。

白名单的解析逻辑有两份实现：
  * Python：`tools/secretsignore.py`（CI 与 `tools/scan_custom.py` 使用）
  * PowerShell：`tools/secretsignore.ps1`（本地 `scan_secrets.ps1` 使用）

**两份必须逐条给出相同结论**。这个文件同时校验"语义正确"和"两侧一致"——
上一轮就是同一逻辑两份实现、又没有测试，结果 PowerShell 版静默跳过了
所有单行文件（`Get-Content` 单行返回标量），看起来"0 命中"。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "tools")
sys.path.insert(0, TOOLS)

import secretsignore  # noqa: E402

# 夹具：既有字面量，也有正则，还有注释与空行
IGNORE_BODY = """\
# 这行是注释：里面提到的 commented-value 不该生效
sk-not-a-real-key

# 正则需要 re: 前缀
re:TOKEN_[0-9]{4}
"""

# 已登记在 .secretsignore 的假值。**不要在源码里写出它的变体**：
# 「截断版」「大写版」「带后缀版」都在运行时构造，否则扫描器会把测试夹具
# 本身当成泄露 —— 它不认识"这只是用例"。
ALLOWED = "sk-not-a-real-key"

# (探测文本, 期望是否放行, 说明)
CASES = [
    ('K = "%s"' % ALLOWED,              True,  "字面量精确匹配放行"),
    ('K = "%s"' % ALLOWED[:-1],         False, "前缀不匹配必须拦截"),
    ('K = "%s-v2"' % ALLOWED,           True,  "行内子串语义：带后缀也放行（已文档化）"),
    ('K = "%s"' % ALLOWED.upper(),      False, "区分大小写：大写不放行"),
    ('K = "commented-value"',           False, "注释里的内容不生效"),
    ('K = "TOKEN_1234"',                True,  "re: 正则生效"),
    ('K = "TOKEN_abcd"',                False, "正则不匹配则拦截"),
    ('K = "TOKEN_12345"',               True,  "正则是 search 而非 fullmatch"),
]


def powershell_exe():
    for name in ("pwsh", "powershell", "powershell.exe"):
        path = shutil.which(name)
        if path:
            return path
    return None


class TestPythonSemantics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ignore_")
        self.ignore = os.path.join(self.tmp, ".secretsignore")
        with open(self.ignore, "w", encoding="utf-8") as fh:
            fh.write(IGNORE_BODY)
        self.matchers = secretsignore.load(self.ignore)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cases(self):
        for text, want, why in CASES:
            with self.subTest(why=why, text=text):
                self.assertEqual(secretsignore.allowed(text, self.matchers),
                                 want, why)

    def test_comment_and_blank_are_ignored(self):
        literals, regexes = self.matchers
        self.assertIn("sk-not-a-real-key", literals)
        self.assertEqual(len(regexes), 1, "注释不该被当成规则")
        self.assertFalse(any("commented-value" in x for x in literals))
        self.assertNotIn("", literals, "空行不该变成规则")

    def test_missing_file_means_no_allowlist(self):
        literals, regexes = secretsignore.load(
            os.path.join(self.tmp, "nope"))
        self.assertEqual((literals, regexes), ([], []))
        self.assertFalse(secretsignore.allowed("sk-not-a-real-key",
                                               (literals, regexes)))

    def test_bom_is_tolerated(self):
        p = os.path.join(self.tmp, "withbom")
        with open(p, "w", encoding="utf-8-sig") as fh:
            fh.write("sk-not-a-real-key\n")
        literals, _ = secretsignore.load(p)
        self.assertEqual(literals, ["sk-not-a-real-key"],
                         "BOM 不该粘在第一条规则上")


class TestParity(unittest.TestCase):
    """Python 与 PowerShell 必须对同一批输入给出完全相同的判定。"""

    def setUp(self):
        self.ps = powershell_exe()
        if not self.ps:
            self.skipTest("本机没有 PowerShell，跳过一致性测试")
        self.tmp = tempfile.mkdtemp(prefix="ignore_parity_")
        self.ignore = os.path.join(self.tmp, ".secretsignore")
        with open(self.ignore, "w", encoding="utf-8-sig") as fh:
            fh.write(IGNORE_BODY)
        self.cases = os.path.join(self.tmp, "cases.txt")
        with open(self.cases, "w", encoding="utf-8") as fh:
            fh.write("\n".join(c[0] for c in CASES) + "\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, argv):
        p = subprocess.run(argv, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        return [ln.strip() for ln in p.stdout.splitlines() if ln.strip() in ("0", "1")]

    def test_python_cli(self):
        got = self._run([sys.executable,
                         os.path.join(TOOLS, "secretsignore.py"),
                         "--ignore", self.ignore,
                         "--probe-file", self.cases])
        want = ["1" if c[1] else "0" for c in CASES]
        self.assertEqual(got, want)

    def test_powershell_matches_python(self):
        # -ExecutionPolicy 只在 Windows 上有意义；Linux 上的 pwsh 会接受但忽略，
        # 这里显式按平台拼，避免 CI（ubuntu）因为参数差异报错
        argv = [self.ps, "-NoProfile"]
        if os.name == "nt":
            argv += ["-ExecutionPolicy", "Bypass"]
        argv += ["-File", os.path.join(TOOLS, "secretsignore.ps1"),
                 "-Ignore", self.ignore, "-ProbeFile", self.cases]
        got = self._run(argv)
        py = self._run([sys.executable,
                        os.path.join(TOOLS, "secretsignore.py"),
                        "--ignore", self.ignore,
                        "--probe-file", self.cases])
        self.assertEqual(len(got), len(CASES),
                         "PowerShell 输出行数不对：%r" % got)
        self.assertEqual(got, py, "两份实现判定不一致")
        want = ["1" if c[1] else "0" for c in CASES]
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main(verbosity=2)
