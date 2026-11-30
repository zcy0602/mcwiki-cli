"""测试公用：从源码目录导入、临时数据目录、断网。"""
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


LANG_ZH = """﻿## 测试用的迷你名字表
item.gold_ingot.name=金锭
item.golden_helmet.name=金头盔
item.apple.name=苹果
tile.chest.name=箱子
tile.gold_block.name=金块
entity.piglin.name=猪灵
enchantment.soul_speed=灵魂疾行
"""
LANG_EN = """## mini lang file
item.gold_ingot.name=Gold Ingot
item.golden_helmet.name=Golden Helmet
item.apple.name=Apple
tile.chest.name=Chest\t#
tile.gold_block.name=Block of Gold
entity.piglin.name=Piglin
enchantment.soul_speed=Soul Speed
"""


class TempHome(unittest.TestCase):
    """每个测试一个空的 MCWIKI_HOME，默认断网"""
    offline = True

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="mcwiki-test-")
        self._env = {k: os.environ.get(k) for k in ("MCWIKI_HOME", "MCWIKI_NO_NETWORK", "MCWIKI_ZIM_DIR",
                                                     "MCWIKI_CACHE_DIR", "MCWIKI_USER_AGENT")}
        os.environ["MCWIKI_HOME"] = self.home
        for k in ("MCWIKI_ZIM_DIR", "MCWIKI_CACHE_DIR", "MCWIKI_USER_AGENT"):
            os.environ.pop(k, None)
        if self.offline:
            os.environ["MCWIKI_NO_NETWORK"] = "1"
        else:
            os.environ.pop("MCWIKI_NO_NETWORK", None)
        from mcwiki import offline
        offline._cache.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.home, ignore_errors=True)

    def write_names(self, zh=LANG_ZH, en=LANG_EN):
        d = os.path.join(self.home, "names")
        os.makedirs(d, exist_ok=True)
        for name, text in (("zh_CN.lang", zh), ("en_US.lang", en)):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        return d

    def run_cli(self, *args):
        """跑一次命令行，返回 (退出码, stdout, stderr)"""
        from mcwiki.cli import main
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = main(list(args))
            except SystemExit as e:  # argparse
                rc = e.code
        return rc, out.getvalue(), err.getvalue()
