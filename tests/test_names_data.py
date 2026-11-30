import json
import os
import unittest
from unittest import mock

from _util import LANG_EN, LANG_ZH, TempHome

from mcwiki import assets, data
from mcwiki.errors import McwikiError
from mcwiki.names import Names


class NamesTest(TempHome):
    def test_lookup(self):
        n = Names(self.write_names())
        self.assertTrue(n.available())
        self.assertEqual(n.item_en("金锭"), "Gold Ingot")
        self.assertEqual(n.item_zh("Chest"), "箱子")         # 值后面的 \t# 注释去掉
        self.assertEqual(n.zh("Damaged Golden Helmet"), "损坏的金头盔")
        self.assertEqual(n.zh("Unknown Thing"), "Unknown Thing")
        self.assertEqual(n.title_en("猪灵"), "Piglin")
        self.assertEqual(n.title_en("灵魂疾行"), "Soul Speed")
        self.assertEqual(n.title_en("堡垒遗迹"), "Bastion Remnant")  # 补充对照表
        self.assertIsNone(n.title_en("不存在的东西"))

    def test_missing_files(self):
        n = Names(os.path.join(self.home, "nope"))
        self.assertFalse(n.available())
        self.assertIsNone(n.item_en("金锭"))
        self.assertEqual(n.zh("Gold Ingot"), "Gold Ingot")
        self.assertEqual(n.title_en("堡垒遗迹"), "Bastion Remnant")


class SetupTest(TempHome):
    def make_bds(self, items=600):
        root = os.path.join(self.home, "bds")
        zh = LANG_ZH + "".join(f"item.x{i}.name=物品{i}\n" for i in range(items))
        en = LANG_EN + "".join(f"item.x{i}.name=Item {i}\n" for i in range(items))
        for sub in ("resource_packs/vanilla/texts", "resource_packs/chemistry/texts"):
            d = os.path.join(root, *sub.split("/"))
            os.makedirs(d)
            for name, text in (("zh_CN.lang", zh), ("en_US.lang", en)):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text if "vanilla" in sub else text[:200])
        return root

    def test_copy_prefers_vanilla(self):
        root = self.make_bds()
        d, _ = assets.find_texts_dir(root)
        self.assertTrue(d.endswith(os.path.join("vanilla", "texts")))
        assets.copy_from(root, log=lambda *a: None)
        self.assertTrue(Names().available())
        self.assertEqual(Names().item_en("物品5"), "Item 5")
        self.assertEqual(assets.info()["source"], d)

    def test_rejects_tiny_file(self):
        with self.assertRaises(McwikiError):
            assets.copy_from(self.make_bds(items=10), log=lambda *a: None)

    def test_missing_dir(self):
        with self.assertRaises(McwikiError):
            assets.find_texts_dir(os.path.join(self.home, "nowhere"))

    def test_download_falls_back_to_mirror(self):
        root = self.make_bds()
        texts = os.path.join(root, "resource_packs", "vanilla", "texts")

        class Resp:
            def __init__(self, path):
                self.f, self.headers = open(path, "rb"), {}

            def read(self):
                return self.f.read()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()

        def fake(url, data=None, timeout=None):
            if "githubusercontent" in url:
                raise OSError("blocked")
            return Resp(os.path.join(texts, url.rsplit("/", 1)[1]))
        with mock.patch("mcwiki.net.request", side_effect=fake):
            assets.download(log=lambda *a: None)
        self.assertIn("jsdelivr", assets.info()["source"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "names", ".download")))


class DataTest(TempHome):
    def setUp(self):
        super().setUp()
        self.names = Names(self.write_names())

    def fake_bucket(self, rows_by_table):
        def api(lang, _post=False, **params):
            if params.get("action") == "bucket":
                table = params["query"].split('"')[1]
                return {"bucket": rows_by_table.get(table, [])}
            raise AssertionError(params)
        return mock.patch("mcwiki.net.api", side_effect=api)

    def test_recipe_grid_zh(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        row = {"page_name": "金头盔", "type": "", "json": json.dumps(
            {"Output": "Golden Helmet", "A1": "Gold Ingot", "B1": "Gold Ingot", "C1": "Gold Ingot",
             "A2": "Gold Ingot", "C2": "Gold Ingot"})}
        with self.fake_bucket({"crafting_recipe": [row, row]}):
            out = data.recipe("zh", "金头盔", names=self.names)
        self.assertIn("合成「金头盔」（Golden Helmet）", out)
        self.assertIn("    | 金锭 | 金锭 | 金锭 |\n    | 金锭 | · | 金锭 |", out)
        self.assertEqual(out.count("【金头盔】"), 1)   # 重复的配方合并

    def test_recipe_en_keeps_english(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        row = {"page_name": "Golden Apple", "json": json.dumps(
            {"Output": "Golden Apple", "shapeless": True, "A1": "Gold Ingot", "B1": "Apple", "C1": "Gold Ingot"})}
        with self.fake_bucket({"crafting_recipe": [row]}):
            out = data.recipe("en", "Golden Apple", names=self.names)
        self.assertIn("Gold Ingot×2 + Apple", out)

    def test_no_recipe_hint(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        with self.fake_bucket({}):
            self.assertIn("没有合成配方", data.recipe("zh", "金锭", names=self.names))

    def test_unknown_chinese_name(self):
        with self.assertRaises(McwikiError) as cm:
            data.to_en("完全不认识", self.names)
        self.assertIn("不知道「完全不认识」的英文名", str(cm.exception))

    def test_redirect_guess_without_data_is_an_error(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        names = Names(os.path.join(self.home, "none"))   # 没有名字表

        def api(lang, _post=False, **params):
            if params.get("action") == "query":
                return {"query": {"redirects": [{"from": "金头盔", "to": "盔甲"}],
                                  "pages": [{"title": "盔甲", "langlinks": [{"lang": "en", "title": "Armor"}]}]}}
            return {"bucket": []}
        with mock.patch("mcwiki.net.api", side_effect=api):
            with self.assertRaises(McwikiError) as cm:
                data.recipe("zh", "金头盔", names=names)
        msg = str(cm.exception)
        self.assertIn("重定向到「盔甲」，按 Armor 查不到", msg)
        self.assertIn("mcwiki --setup", msg)

    def test_direct_page_langlink_trusted(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        names = Names(os.path.join(self.home, "none"))
        row = {"page_name": "末影箱", "json": json.dumps({"Output": "Ender Chest", "B2": "Eye of Ender"})}

        def api(lang, _post=False, **params):
            if params.get("action") == "query":
                return {"query": {"pages": [{"title": "末影箱", "langlinks": [{"lang": "en", "title": "Ender Chest"}]}]}}
            return {"bucket": [row]}
        with mock.patch("mcwiki.net.api", side_effect=api):
            out = data.recipe("zh", "末影箱", names=names)
        self.assertIn("（经中文 wiki「末影箱」页的语言链接）", out)
        self.assertIn("Eye of Ender", out)

    def test_drops_bedrock_default(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        j = {"bedrock": {"0": {"quantitytext": "0–1", "dropchance": {"numerator": 1, "denominator": 2}}},
             "java": {"0": {"quantitytext": "0–1", "dropchance": {"numerator": 1, "denominator": 1}}}}
        with self.fake_bucket({"droptable": [{"page_name": "猪灵", "json": json.dumps(j)}]}):
            self.assertIn("- 猪灵：0–1 个，概率 50%", data.drops("zh", "金锭", names=self.names))
            self.assertIn("概率 100%", data.drops("zh", "金锭", edition="java", names=self.names, refresh=True))

    def test_bucket_stale_cache_when_offline(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        with self.fake_bucket({"trade": []}):
            data.bucket("zh", "trade", ["json"], "given_item", "Emerald")
        os.environ["MCWIKI_NO_NETWORK"] = "1"
        notes = []
        self.assertEqual(data.bucket("zh", "trade", ["json"], "given_item", "Emerald", refresh=True, notes=notes), [])
        self.assertTrue(notes and "缓存" in notes[0])


if __name__ == "__main__":
    unittest.main()
