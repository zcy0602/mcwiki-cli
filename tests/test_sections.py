import unittest

from _util import fixture

from mcwiki.sections import find_section, grep, pick, render, split_sections, toc, truncate


class Sections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.secs = split_sections(fixture("page_zh.html"))

    def test_numbering(self):
        got = [(s["num"], s["title"]) for s in self.secs]
        self.assertEqual(got, [("0", "导语"), ("1", "生成"), ("1.1", "合成"), ("2", "行为"), ("2.1", "敌对状态的程度"),
                               ("3", "历史"), ("3.1", "Java版"), ("3.2", "基岩版"), ("4", "数据")])

    def test_size_includes_children(self):
        by = {s["num"]: s for s in self.secs}
        self.assertEqual(by["2"]["size"], by["2"]["own"] + by["2.1"]["own"])

    def test_toc(self):
        t = toc(self.secs)
        self.assertTrue(t.startswith("1 生成  ("))
        self.assertIn("\n  2.1 敌对状态的程度  (", t)

    def test_find_by_number_title_partial_path_anchor(self):
        idx = {s["num"]: i for i, s in enumerate(self.secs)}
        self.assertEqual(find_section(self.secs, "2.1"), [idx["2.1"]])
        self.assertEqual(find_section(self.secs, "敌对状态的程度"), [idx["2.1"]])
        self.assertEqual(find_section(self.secs, "敌对"), [idx["2.1"]])
        self.assertEqual(find_section(self.secs, "历史/基岩版"), [idx["3.2"]])
        self.assertEqual(find_section(self.secs, "java版"), [idx["3.1"]])   # 不分大小写

    def test_pick_includes_subsections_and_notes(self):
        blocks, notes = pick(self.secs, ["行为", "不存在的节"])
        self.assertEqual([s["num"] for s in blocks[0]], ["2", "2.1"])
        self.assertTrue(any("不存在的节" in n for n in notes))
        text = render(blocks[0])
        self.assertTrue(text.startswith("## 2 行为\n- 会攻击玩家"))
        self.assertIn("### 2.1 敌对状态的程度\n它在看到玩家", text)

    def test_pick_ambiguous_note(self):
        _, notes = pick(self.secs, ["版"])  # Java版、基岩版
        self.assertTrue(any("有 2 处" in n for n in notes))

    def test_grep(self):
        g = grep(self.secs, "金锭|金剑", 0)
        self.assertTrue(g.startswith("匹配 3 行："))
        self.assertIn("§0 导语\n> | 可对其使用 | 金锭；命名牌 |", g)
        self.assertIn("§1.1 合成\n> 〔合成：", g)
        self.assertIn("§2 行为\n>   - 持有金剑时更凶", g)

    def test_grep_title_match_and_bad_regex(self):
        self.assertIn("（标题匹配）", grep(self.secs, "基岩版"))
        self.assertIn("没有匹配", grep(self.secs, "[未闭合"))

    def test_truncate(self):
        text = "第一行\n" * 100
        shown, more = truncate(text, 50)
        self.assertLessEqual(len(shown), 50)
        self.assertEqual(len(shown) + more, len(text))
        self.assertEqual(truncate(text, 0), (text, 0))


if __name__ == "__main__":
    unittest.main()
