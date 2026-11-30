"""命令行端到端（不联网：页面预先放进缓存）"""
import unittest

from _util import TempHome, fixture

from mcwiki import __version__, cache, pages


class Cli(TempHome):
    def setUp(self):
        super().setUp()
        cache.write(pages._page_path("zh", "测试生物"),
                    {"title": "测试生物", "revid": 42, "html": fixture("page_zh.html"), "langlinks": {},
                     "redirected_from": None, "fragment": None, "fetched": "2026-11-30 12:00"})

    def test_default_lead_and_toc(self):
        rc, out, err = self.run_cli("测试生物")
        self.assertEqual(rc, 0, err)
        self.assertTrue(out.startswith("【测试生物】https://zh.minecraft.wiki/w/测试生物  (rev 42，取于 2026-11-30 12:00)\n"))
        self.assertIn("| 最大生命值 | 16 |", out)
        self.assertIn("目录（括号里是字数）：\n1 生成  (", out)
        self.assertNotIn("## 1 生成", out)

    def test_section_and_fragment(self):
        rc, out, _ = self.run_cli("测试生物", "-s", "2.1")
        self.assertEqual(rc, 0)
        self.assertIn("### 2.1 敌对状态的程度\n它在看到玩家", out)
        rc, out, _ = self.run_cli("测试生物#历史/基岩版")
        self.assertIn("### 3.2 基岩版", out)

    def test_missing_section_exit_1(self):
        rc, _, err = self.run_cli("测试生物", "-s", "没有这节")
        self.assertEqual(rc, 1)
        self.assertIn("没有“没有这节”这一节", err)

    def test_grep_toc_all_max(self):
        self.assertIn("§2 行为", self.run_cli("测试生物", "--grep", "金剑")[1])
        self.assertNotIn("目录", self.run_cli("测试生物", "--toc")[1])
        rc, out, _ = self.run_cli("测试生物", "--all", "--max", "200")
        self.assertIn("…（后面还有", out)

    def test_multiword_title_joined(self):
        rc, _, err = self.run_cli("测试", "生物")   # “测试 生物”不在缓存里，又断网
        self.assertEqual(rc, 1)
        self.assertIn("连不上", err)

    def test_offline_without_pack(self):
        rc, _, err = self.run_cli("测试生物", "--offline")
        self.assertEqual(rc, 1)
        self.assertIn("没有中文离线包", err)
        self.assertNotIn("Traceback", err)

    def test_data_offline_hint(self):
        rc, _, err = self.run_cli("--recipe", "金头盔", "--offline")
        self.assertEqual(rc, 1)
        self.assertIn("离线包里没有", err)

    def test_usage_errors(self):
        self.assertEqual(self.run_cli()[0], 2)
        self.assertEqual(self.run_cli("x", "--en", "--zh")[0], 2)

    def test_version(self):
        rc, out, _ = self.run_cli("--version")
        self.assertEqual((rc, out.strip()), (0, f"mcwiki {__version__}"))

    def test_doctor_offline(self):
        self.write_names()
        rc, out, _ = self.run_cli("--doctor")
        self.assertIn("名字表   ✓", out)
        self.assertIn("✗ 两个 wiki 都连不上", out)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
