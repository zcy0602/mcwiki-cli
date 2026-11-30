import unittest

from _util import fixture

from bs4 import BeautifulSoup

from mcwiki.text import flatten_table, html_to_text, postprocess


class PageText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = fixture("page_zh.html")
        cls.text = html_to_text(cls.html)

    def test_infobox_rows(self):
        self.assertIn("| 最大生命值 | 16 |", self.text)            # 心形图标的换算删掉
        self.assertIn("| 攻击力 | Java版：简单：3；普通：4 |", self.text)  # 换行变“；”，冒号后面不加
        self.assertIn("| 可对其使用 | 金锭；命名牌 |", self.text)

    def test_dropped(self):
        for junk in ("导航框", "HTML 注释", "[1]", "某某的界面截图", "只在手机版", "chestNames", "正在加载", "Invicon"):
            self.assertNotIn(junk, self.text)

    def test_only_marker_without_caret(self):
        self.assertIn("它生成于下界。[仅Java版]", self.text)
        self.assertNotIn("^(", self.text)

    def test_crafting_grid(self):
        self.assertIn("〔合成：aaa/abb/bb·（a=下界合金碎片，b=金锭） ⇒ 下界合金锭〕", self.text)

    def test_furnace_fuel(self):
        self.assertIn("〔熔炉：粗铁 + 燃料 煤炭/木炭 ⇒ 铁锭〕", self.text)

    def test_lists(self):
        self.assertIn("- 会攻击玩家\n  - 持有金剑时更凶\n- 会以物易物", self.text)

    def test_definition_lists(self):
        self.assertIn("名词\n  名词的解释", self.text)
        self.assertIn("参见：另一个页面", self.text)

    def test_math_mathml_linearized(self):
        self.assertIn("落地伤害为 min{2(h − 1), 40} 点，经验为 x/5。", self.text)

    def test_rowspan_th_copied_down(self):
        self.assertIn("| 版本 | 说明 |", self.text)
        self.assertIn("| 1.16.0 | 加入了测试生物。 |", self.text)
        self.assertIn("| 1.16.0 | 修改了掉落物。 |", self.text)

    def test_caption_and_superscript_in_cells(self):
        self.assertIn("【质因数】", self.text)
        self.assertIn("| 9 | 3² |", self.text)
        self.assertIn("| 52 | 2² × 13 |", self.text)

    def test_multilevel_header_and_group_rows(self):
        self.assertIn("| 物品 | 堆叠数·3× | 堆叠数·4× |", self.text)
        self.assertIn("| 金块 | 10% | 5% |", self.text)
        self.assertIn("【藏宝室】", self.text)

    def test_video_placeholder(self):
        self.assertIn("〔视频：youtube abc123〕", self.text)

    def test_keep_links(self):
        t = html_to_text(self.html, keep_links=True)
        self.assertIn("下界〔下界〕", t)
        self.assertNotIn("〔#cite", t)


class Tables(unittest.TestCase):
    def table(self, html):
        return flatten_table(BeautifulSoup(html, "html.parser").find("table"))

    def test_duplicate_icon_and_name_columns_merged(self):
        t = self.table("<table><tr><th colspan=2>名字</th><th>数量</th></tr>"
                       "<tr><td>金锭</td><td>金锭</td><td>3</td></tr><tr><td>铁锭</td><td></td><td>3</td></tr></table>")
        self.assertEqual(t, "| 名字 | 数量 |\n| 金锭 | 3 |\n| 铁锭 | 3 |")

    def test_numeric_columns_not_merged(self):
        t = self.table("<table><tr><th colspan=2>值</th></tr><tr><td>1</td><td>1</td></tr></table>")
        self.assertEqual(t, "【值】\n| 1 | 1 |")

    def test_data_colspan_only_first_column(self):
        t = self.table("<table><tr><th>a</th><th>b</th><th>c</th></tr><tr><td colspan=2>x</td><td>y</td></tr>"
                       "<tr><td>1</td><td>2</td><td>3</td></tr></table>")
        self.assertEqual(t, "| a | b | c |\n| x |  | y |\n| 1 | 2 | 3 |")

    def test_empty_columns_dropped(self):
        t = self.table("<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td></td></tr></table>")
        self.assertEqual(t, "| a |\n| 1 |")

    def test_all_header_table(self):
        t = self.table("<table><tr><th>A</th><th>B</th></tr><tr><th>C</th><th>D</th></tr></table>")
        self.assertEqual(t, "| A | B |\n| C | D |")

    def test_nested_table_ignored_by_outer(self):
        t = self.table("<table><tr><th>外</th></tr><tr><td><table><tr><td>里</td></tr></table></td></tr></table>")
        self.assertEqual(t, "【外】\n| 里 |")   # 单值表头当标题；里层表只算一格

    def test_bad_span_values(self):
        t = self.table('<table><tr><td colspan="x">a</td><td rowspan="999999">b</td></tr></table>')
        self.assertIn("| a | b |", t)


class Postprocess(unittest.TestCase):
    def test_duplicate_paragraph(self):
        self.assertEqual(postprocess("一段很长的提示文字啊啊\n\n一段很长的提示文字啊啊\n\n别的"), "一段很长的提示文字啊啊\n\n别的")

    def test_nbsp_and_trailing_space(self):
        self.assertEqual(postprocess("a b  \n"), "a b")

    def test_heart_icons(self):
        self.assertEqual(postprocess("生命值 20（♥ ♥ × 10）"), "生命值 20")


class Scripts(unittest.TestCase):
    def test_sup_sub(self):
        t = html_to_text("<p>10<sup>6</sup> H<sub>2</sub>O x<sup>n</sup> A<sup>[需要验证]</sup></p>")
        self.assertEqual(t, "10⁶ H₂O x^(n) A[需要验证]")

    def test_broken_bracket_sup(self):
        self.assertEqual(html_to_text("<p>x<sup>[<span>discuss</span></sup><sup>]</sup></p>"), "x[discuss]")

    def test_tex_annotation_preferred(self):
        t = html_to_text('<p><math><semantics><mrow/><annotation encoding="application/x-tex">'
                         '{\\displaystyle x^{2}}</annotation></semantics></math></p>')
        self.assertEqual(t, "$x^{2}$")

    def test_cases_table(self):
        t = html_to_text("<p><math><mrow><mo>{</mo><mtable><mtr><mtd><mn>1</mn><mo>,</mo></mtd><mtd><mtext>if a</mtext></mtd></mtr>"
                         "<mtr><mtd><mn>2</mn><mo>,</mo></mtd><mtd><mtext>otherwise</mtext></mtd></mtr></mtable></mrow></math></p>")
        self.assertEqual(t, "{ 1, if a; 2, otherwise")


if __name__ == "__main__":
    unittest.main()
