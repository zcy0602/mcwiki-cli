"""联网回归测试：对真实的 wiki 跑一遍命令行（会用你自己的缓存、名字表和离线包）。

  python tests/live_regression.py            # 用缓存
  python tests/live_regression.py --fresh    # 不用缓存（wiki 页面改了的话某些断言可能要更新）
  python tests/live_regression.py 合成 离线   # 只跑说明里含这些词的

每条检查对应一个修过的问题。失败时先看是不是 wiki 页面改了，再看是不是脚本坏了。
单元测试（不联网）在 tests/test_*.py：python -m unittest discover -s tests
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
FRESH = ["--refresh"] if "--fresh" in sys.argv else []
ONLY = [a for a in sys.argv[1:] if not a.startswith("--")]
EMPTY_CACHE = tempfile.mkdtemp(prefix="mcwiki-live-")


def run(*args):
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), PYTHONIOENCODING="utf-8")
    if args and args[0] == "NO_NETWORK":  # 模拟断网 + 空缓存，测自动改用离线包
        env.update(MCWIKI_NO_NETWORK="1", MCWIKI_CACHE_DIR=EMPTY_CACHE)
        args = args[1:]
    r = subprocess.run([sys.executable, "-m", "mcwiki", *args, *FRESH], capture_output=True, timeout=180, env=env)
    return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")


CASES = [
    # (说明, 参数, 必须包含, 不能包含, 期望退出码)
    ("信息框压成一行一行", ["猪灵"], ["| 最大生命值 | 16 |", "目录"], ["♥", "（ ）"], 0),
    ("信息框单元格用；分隔、行内不多空格", ["猪灵"], ["弹射物（箭，持有弩）："], ["（ 箭 ，"], 0),
    ("取一节", ["猪灵", "-s", "敌对状态的程度"], ["3.1.2 敌对状态的程度", "重度敌对"], [], 0),
    ("目录带字数", ["猪灵", "--toc"], ["3.1.2 敌对状态的程度  ("], [], 0),
    ("父节/子节路径", ["猪灵", "-s", "历史/基岩版"], ["8.2 基岩版"], [], 0),
    ("页名#章节", ["猪灵#以物易物"], ["3.4 以物易物"], [], 0),
    ("勾叉表格 + 只有图标的表头", ["盔甲", "-s", "魔咒"], ["| 魔咒（最高等级） | 头盔；海龟壳 | 胸甲 | 护腿 | 靴子 |", "| 保护（IV） | ✓ | ✓ | ✓ | ✓ |"], [], 0),
    ("数值表、不换行空格", ["盔甲", "-s", "提供属性"], ["| 金 | 11 | 2 | 5 | 3 | 1 |"], [" "], 0),
    ("多层表头合并", ["堡垒遗迹", "-s", "战利品"], ["| 物品 | 堆叠数·3× |", "藏宝室】"], [], 0),
    ("数据行的 th colspan 不复制", ["猪灵", "-s", "历史/基岩版"], ["| 1.16.0 | 1.16.0.51 | 加入了猪灵。 |"], ["1.16.0.51 | 1.16.0.51"], 0),
    ("手机版重复的提示框删掉、电脑版留着", ["堡垒遗迹"], ["见教程:征服堡垒遗迹。"], ["见教程:征服堡垒遗迹。\n\nWiki上有与该主题相关的教程！\n\n见教程:征服堡垒遗迹。"], 0),
    ("“主条目/参见”这类导航文字留着", ["堡垒遗迹", "-s", "战利品"], ["参见：战利品表"], [], 0),
    ("合成格写成形状 + 图例", ["下界合金锭", "--grep", "〔"], ["aaa/abb/bb·（a=下界合金碎片，b=金锭）", "〔锻造台："], [], 0),
    ("熔炉燃料格", ["铁锭", "--grep", "〔熔炉"], ["燃料 煤炭"], [], 0),
    ("酿造台不画箭头", ["酿造", "--grep", "〔酿造台"], ["〔酿造台：水瓶 + 下界疣〕"], [], 0),
    ("英文合成格产物名", ["Netherite_Ingot", "--en", "--grep", "〔Crafting"], ["⇒ Netherite Ingot〕"], ["⇒ 〕"], 0),
    ("英文页 JSON 数据块删掉", ["Bastion_Remnant", "--en", "--all", "--max", "0"], ["Lodestone"], ['"chestNames"', "<sup>", '"invimages"'], 0),
    ("英文心形 emoji 删掉", ["Piglin", "--en"], ["| Health points | 16HP |"], ["❤"], 0),
    ("计算器“正在加载”删掉", ["信标", "--all", "--max", "0"], ["信标"], ["正在加载", "JavaScript"], 0),
    ("中文页名 --en 跳英文页", ["猪灵", "--en", "--toc"], ["【Piglin】", "Aggravation"], [], 0),
    ("英文页名 --zh 跳中文页", ["Bartering", "--zh", "--toc"], ["【以物易物】"], [], 0),
    ("整页 grep", ["猪灵", "--grep", "金块", "-C", "0"], ["§3.1 敌对性", "> "], [], 0),
    ("输出截断", ["盔甲", "--all"], ["…（后面还有"], [], 0),
    ("视频换成一行字", ["Piglin", "--en", "-s", "Videos"], ["〔视频：youtube"], ["JavaScript"], 0),
    ("物品栏展示控件不画箭头", ["Bedrock_Edition_1.21.0", "--en", "--grep", "Copper Bulb"], ["〔Items："], ["⇒ 〕"], 0),
    ("页面不存在", ["这个页面肯定不存在qq"], ["没有「这个页面肯定不存在qq」"], ["Traceback"], 1),
    ("页名有空格不加引号", ["Golden", "Helmet", "--en", "--toc"], ["【Golden Helmet】"], [], 0),
    # 1.0 新增/修好的
    ("[仅基岩版] 不再写成 ^([…])", ["猪灵", "--all", "--max", "0"], ["[仅基岩版]", "[仅Java版]"], ["^([仅"], 0),
    ("表格单元格里的上标（质因数 3²）", ["经验", "-s", "经验等级"], ["| 2 | 16 | 9 | 3² |"], ["| 9 | 32 |"], 0),
    ("表格标题 <caption> 保留", ["钓鱼", "-s", "2"], ["【丛林生物群系以外的捕获概率】"], [], 0),
    ("MathML 公式写成一行", ["铁砧", "-s", "下落的方块"], ["min{2(h − 1), 40}"], ["𝗁", "⁡"], 0),
    ("英文公式 + 分段函数", ["Armor", "--en", "-s", "Damage formulas"], ["armorPoints/5", "if damage ≥ BreakingPoint;"], ["\\mathsf", ",,"], 0),
    ("图片说明删掉", ["锻造台", "-s", "用途"], [], ["Java版中锻造台的界面"], 0),
    ("合成配方（中文名）", ["--recipe", "金头盔"], ["| 金锭 | 金锭 | 金锭 |", "| 金锭 | · | 金锭 |"], [], 0),
    ("合成配方（游戏名和 wiki 名不同）", ["--recipe", "末影箱"], ["末影之眼"], [], 0),
    ("合成配方没有时的提示", ["--recipe", "下界合金头盔"], ["没有合成配方", "-s 获取"], [], 0),
    ("掉落（基岩版默认）", ["--drops", "烈焰棒"], ["烈焰人", "基岩版"], ["僅"], 0),
    ("掉落（Java）", ["--drops", "烈焰棒", "--java"], ["Java版", "50% / 75%"], [], 0),
    ("交易 + 备注渲染成简体", ["--trade", "附魔书"], ["图书管理员", "注："], ["-{}-", "''", "（）"], 0),
    ("英文模式物品名保持英文", ["--recipe", "Golden Apple", "--en"], ["| Gold Ingot | Apple | Gold Ingot |"], [], 0),
    ("全文搜索", ["--search", "灵魂疾行"], ["灵魂疾行"], [], 0),
    ("环境检查", ["--doctor"], ["zh.minecraft.wiki", "✓"], ["Traceback"], 0),
]

# 离线包相关；没有离线包时跳过
OFFLINE_CASES = [
    ("离线：英文页、信息框", ["Piglin", "--en", "--offline"], ["(离线包 ", "| Health points | 16HP |"], ["❤"], 0),
    ("离线：中文页名用名字表转英文", ["猪灵", "--offline", "-s", "Aggravation"], ["「猪灵」→「Piglin」", "3.1 Aggravation"], [], 0),
    ("离线：结构页用补充对照表", ["堡垒遗迹", "--offline", "--toc"], ["【Bastion Remnant】"], [], 0),
    ("离线：重定向和大小写", ["golden helmet", "--en", "--offline", "--toc"], ["【Golden Helmet】", "重定向"], [], 0),
    ("离线：合成格", ["Netherite_Ingot", "--en", "--offline", "--grep", "〔Crafting"], ["aaa/abb/bb·", "⇒ Netherite Ingot〕"], [], 0),
    ("离线：JSON 和视频都清掉", ["Bastion_Remnant", "--en", "--offline", "--all", "--max", "0"], ["Lodestone"], ['"chestNames"', "JavaScript"], 0),
    ("离线：全文搜索", ["--search", "soul speed", "--offline"], ["离线包", "Soul Speed"], [], 0),
    ("离线：链接是相对路径", ["Piglin", "--en", "--offline", "-s", "Bartering", "--links"], ["〔Bartering〕"], [], 0),
    ("离线：数据查询给提示", ["--recipe", "金头盔", "--offline"], ["离线包里没有"], ["Traceback"], 1),
    ("离线：查不到的页面", ["Piglinzzz", "--en", "--offline"], ["没有「Piglinzzz」"], ["Traceback"], 1),
    ("断网自动改用离线包", ["NO_NETWORK", "Ancient_City", "--en", "--toc"], ["改用离线包", "【Ancient City】"], [], 0),
    ("断网 + 中文页名", ["NO_NETWORK", "远古城市", "--toc"], ["「远古城市」→「Ancient City」", "改用离线包"], [], 0),
    ("断网 + 名字转不了：两件事都说", ["NO_NETWORK", "不知道的东西"], ["连不上", "离线包也用不上"], ["Traceback"], 1),
    ("断网搜索改用离线包", ["NO_NETWORK", "--search", "warden"], ["改用离线包", "Warden"], [], 0),
]


def main():
    from mcwiki import offline
    has_zim = any(z["archive"] is not None for z in offline.catalog())
    cases = CASES + (OFFLINE_CASES if has_zim else [])
    if not has_zim:
        print("（没有离线包，跳过离线测试）")
    if ONLY:
        cases = [c for c in cases if any(w in c[0] for w in ONLY)]
    fails = 0
    for desc, args, must, mustnt, rc_want in cases:
        rc, out = run(*args)
        problems = [f"缺少 {m!r}" for m in must if m not in out] + [f"不该有 {m!r}" for m in mustnt if m in out]
        if rc != rc_want:
            problems.append(f"退出码 {rc}（应为 {rc_want}）")
        if "Traceback" in out:
            problems.append("报错：" + out[out.index("Traceback"):][-400:])
        print(("PASS " if not problems else "FAIL ") + desc + ("" if not problems else "\n     " + "\n     ".join(problems)),
              flush=True)
        fails += bool(problems)
    print(f"\n{len(cases) - fails}/{len(cases)} 通过")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
