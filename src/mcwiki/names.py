"""中英文名对照。

wiki 的结构化数据（Bucket）里物品名都是英文，英文离线包只认英文页名，所以要一张中英对照表。
最准的是游戏自己的名字表 zh_CN.lang + en_US.lang（同一个键对应中英文），`mcwiki --setup` 会下载
（来源：Mojang 官方仓库 bedrock-samples），也可以从基岩版服务器/游戏目录里拷。没有名字表时退回到中文 wiki
页面的英文语言链接（要联网）。
"""
import os
import re

from . import config

LANG_FILES = ("zh_CN.lang", "en_US.lang")
CJK = re.compile(r"[一-鿿]")

# 游戏名字表里没有的：结构、维度、机制页
EXTRA_TITLES = {
    "堡垒遗迹": "Bastion Remnant", "下界要塞": "Nether Fortress", "要塞": "Stronghold", "末地城": "End City",
    "远古城市": "Ancient City", "试炼密室": "Trial Chambers", "林地府邸": "Woodland Mansion", "海底神殿": "Ocean Monument",
    "村庄": "Village", "废弃矿井": "Mineshaft", "沙漠神殿": "Desert Pyramid", "丛林神庙": "Jungle Pyramid",
    "掠夺者前哨站": "Pillager Outpost", "沉船": "Shipwreck", "海底废墟": "Ocean Ruins", "废弃传送门": "Ruined Portal",
    "古迹废墟": "Trail Ruins", "地牢": "Monster Room", "下界": "The Nether", "末地": "The End", "主世界": "Overworld",
    "魔咒": "Enchanting", "附魔": "Enchanting", "酿造": "Brewing", "交易": "Trading", "以物易物": "Bartering",
    "盔甲": "Armor", "伤害": "Damage", "经验": "Experience", "生物群系": "Biome", "状态效果": "Effect",
    "药水": "Potion", "红石电路": "Redstone circuits", "区块": "Chunk", "刷怪笼": "Monster Spawner",
    "生成": "Spawn", "掉落物": "Drops", "食物": "Food", "钓鱼": "Fishing",
    "坐标": "Coordinates", "进度": "Advancement", "成就": "Achievement", "命令": "Commands",
}


def is_cjk(s):
    return bool(CJK.search(s or ""))


def load_lang(path):
    """读 .lang：key=value，# 开头是注释，值后面可能跟着“\\t#注释”"""
    d = {}
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.rstrip("\r\n").split("=", 1)
                d[k.strip()] = v.split("\t#")[0].strip()
    return d


class Names:
    def __init__(self, directory=None):
        self.dir = directory or config.names_dir()
        self._z2e = self._e2z = self._t2e = None
        self.loaded = False

    def available(self):
        return all(os.path.exists(os.path.join(self.dir, f)) for f in LANG_FILES)

    def _load(self):
        if self._z2e is not None:
            return
        self._z2e, self._e2z, self._t2e = {}, {}, {}
        if not self.available():
            return
        try:
            zh, en = (load_lang(os.path.join(self.dir, f)) for f in LANG_FILES)
        except (OSError, UnicodeDecodeError):
            return
        self.loaded = True
        for k, v in zh.items():
            if k.startswith(("item.", "tile.")) and k.endswith(".name") and k in en and v and en[k]:
                self._z2e.setdefault(v, en[k])
                self._e2z.setdefault(en[k], v)
        # 页名用：后面的覆盖前面的，优先级 药水/效果 < 魔咒 < 生物 < 方块 < 物品
        for pat in (r"^potion\.\w+$", r"^effect\.\w+$", r"^enchantment\.[\w.]+$", r"^entity\.\w+\.name$",
                    r"^tile\.[\w.]+\.name$", r"^item\.[\w.]+\.name$"):
            rx = re.compile(pat)
            for k, v in zh.items():
                if rx.match(k) and k in en and v and en[k]:
                    self._t2e[v] = en[k]

    def item_en(self, zh_name):
        self._load()
        return self._z2e.get(zh_name)

    def item_zh(self, en_name):
        self._load()
        return self._e2z.get(en_name)

    def similar(self, zh_name, n=8):
        self._load()
        return [z for z in self._z2e if zh_name in z or z in zh_name][:n]

    def title_en(self, zh_title):
        """中文页名 → 英文页名（离线包只有英文时用）。找不到返回 None"""
        self._load()
        t = zh_title.strip()
        return EXTRA_TITLES.get(t) or self._t2e.get(t) or self._z2e.get(t)

    def zh(self, en_name):
        """英文物品名 → 中文（找不到就原样）。处理 “Damaged X”“Any X” 这类前缀"""
        self._load()
        n = en_name.strip()
        if n in self._e2z:
            return self._e2z[n]
        m = re.fullmatch(r"(Damaged|Any|Matching) (.+)", n)
        if m:
            pre = {"Damaged": "损坏的", "Any": "任意", "Matching": "相同的"}[m.group(1)]
            rest = m.group(2)
            return pre + self._e2z.get(rest, self._e2z.get(rest.rstrip("s"), rest))
        return n


_default = None


def default():
    global _default
    if _default is None or _default.dir != config.names_dir():
        _default = Names()
    return _default
