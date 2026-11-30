"""mcwiki 命令行。"""
import argparse
import os
import sys
import time

from . import __version__, assets, cache, config, data, net, offline, pages
from .errors import McwikiError, NetworkError, PageNotFound
from .names import default as default_names
from .sections import grep, pick, render, split_sections, toc, truncate

DEFAULT_MAX = 15000

DESCRIPTION = "查 Minecraft Wiki（默认中文 zh.minecraft.wiki 简体，--en 查英文 minecraft.wiki），按章节输出纯文本。"
EXAMPLES = """\
例子：
  mcwiki 猪灵                         导语 + 信息框 + 目录（每节带字数，先看目录再决定取哪节）
  mcwiki 猪灵 --toc                   只看目录
  mcwiki 猪灵 -s 敌对状态的程度        取一节（含下级小节），可写多次；也可以写目录编号 3.1.2、
                                     “父节/子节”（历史/基岩版），或者 猪灵#以物易物
  mcwiki 猪灵 --grep '金块|金锭' -C 1  整页找（正则，不分大小写），标出在哪一节
  mcwiki 猪灵 --en -s Aggravation     中文页名 + --en 自动跳到英文页；英文页名 + --zh 反过来
  mcwiki Golden Helmet --en           页名有空格可以不加引号
  mcwiki --search 灵魂疾行             全文搜索，列页名和片段
  mcwiki --recipe 金头盔               合成配方（物品名中英文都行）
  mcwiki --drops 烈焰棒 [--java]       哪些生物掉这个（默认基岩版数据）
  mcwiki --trade 附魔书                村民/流浪商人怎么买卖这个

第一次用先运行 mcwiki --setup（下载游戏名字表，中英物品名互查用），mcwiki --doctor 检查环境。
连不上 wiki 时：有旧缓存用旧缓存，再不行用离线包（Kiwix .zim，见 README）。
输出默认最多 15000 字，超了会截断并提示；退出码：0 成功，1 查不到/出错，2 参数不对。"""


def build_parser():
    ap = argparse.ArgumentParser(prog="mcwiki", description=DESCRIPTION, epilog=EXAMPLES,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page", nargs="*", help="页名，中文或英文；可以写成 页名#章节")
    g = ap.add_argument_group("看页面")
    g.add_argument("--toc", action="store_true", help="只看目录")
    g.add_argument("-s", "--section", action="append", metavar="章节", help="取一节：标题、部分标题、编号、父节/子节")
    g.add_argument("--grep", metavar="正则", help="整页里找，标出在哪一节")
    g.add_argument("-C", "--context", type=int, default=1, metavar="N", help="--grep 显示前后几行（默认 1）")
    g.add_argument("--all", action="store_true", help="全文")
    g.add_argument("--links", action="store_true", help="保留链接目标，写成〔页名〕")
    g.add_argument("--max", type=int, default=DEFAULT_MAX, metavar="字数", help=f"最多输出多少字，0 = 不限（默认 {DEFAULT_MAX}）")
    q = ap.add_argument_group("查数据（wiki 的数据库，要联网，结果缓存 7 天）")
    q.add_argument("--search", metavar="关键词", help="全文搜索")
    q.add_argument("--recipe", metavar="物品", help="合成配方")
    q.add_argument("--drops", metavar="物品", help="哪些生物掉这个")
    q.add_argument("--java", action="store_true", help="--drops 用 Java 版数据（默认基岩版）")
    q.add_argument("--trade", metavar="物品", help="村民/流浪商人交易")
    s = ap.add_argument_group("语言和来源")
    s.add_argument("--en", action="store_true", help="查英文 wiki")
    s.add_argument("--zh", action="store_true", help="英文页名 → 对应的中文页")
    s.add_argument("--offline", action="store_true", help="只用离线包")
    s.add_argument("--refresh", action="store_true", help="不用缓存，重新取")
    s.add_argument("--zim", action="append", default=[], metavar="路径", help="离线包文件或目录（可写多次）")
    m = ap.add_argument_group("维护")
    m.add_argument("--setup", nargs="?", const="", metavar="目录",
                   help="准备游戏名字表：不带参数就从 Mojang 官方仓库下载，带目录就从本机的 BDS/游戏目录里拷")
    m.add_argument("--doctor", action="store_true", help="检查环境：数据目录、名字表、离线包、网络")
    m.add_argument("--version", action="version", version=f"mcwiki {__version__}")
    return ap


# ---------- 输出 ----------
class Out:
    def __init__(self):
        self.notes = []

    def note(self, msg):
        self.notes.append(msg)

    def flush_notes(self):
        for n in self.notes:
            print(f"（{n}）", file=sys.stderr)
        self.notes = []
        sys.stderr.flush()

    def emit(self, text, limit=0):
        self.flush_notes()
        shown, more = truncate(text, limit)
        print(shown)
        if more:
            print(f"\n…（后面还有 {more} 字没显示；用 -s 取具体某一节、--grep 找关键词，或 --max 0 不截断）")


def _fix_stdio():
    """被管道接走（AI、脚本）时一律输出 UTF-8；终端里编码不变，碰到印不出来的字换成 ?"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if os.environ.get("PYTHONIOENCODING") or stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


# ---------- 各个命令 ----------
def cmd_search(a, lang, out):
    zim = a.zim

    def offline_search():
        return offline.search(lang if offline.zim_for(lang, zim) else "en", a.search, extra=zim)
    if a.offline:
        res = offline_search()
    else:
        try:
            res = pages.search(lang, a.search)
        except NetworkError as e:
            if not (offline.zim_for(lang, zim) or offline.zim_for("en", zim)):
                raise
            out.note(f"{e}；改用离线包")
            res = offline_search()
    lines = []
    if res["source"].startswith("离线包"):
        lines.append(f"（{res['source']}）")
    if res["exact"]:
        lines.append("页名匹配：" + "、".join(res["exact"]))
    for title, snip in res["hits"]:
        lines.append(f"- {title}：{snip[:120]}")
    if not res["hits"]:
        lines.append("没搜到。")
    elif res["total"] and res["total"] > len(res["hits"]):
        lines.append(f"（约 {res['total']} 个结果，这里列了前 {len(res['hits'])} 个）")
    out.emit("\n".join(lines))
    return 0


def cmd_data(a, lang, out):
    if a.offline:
        raise McwikiError("--recipe/--drops/--trade 查的是 wiki 的在线数据库，离线包里没有；"
                          "离线时可以看物品页的 -s Obtaining / Crafting（英文包）")
    names = default_names()
    if lang == "zh" and not names.available():
        out.note("还没有游戏名字表，部分物品名会显示英文。运行 mcwiki --setup 下载")
    texts = []
    try:
        if a.recipe:
            texts.append(data.recipe(lang, a.recipe, a.refresh, names, out.notes))
        if a.drops:
            texts.append(data.drops(lang, a.drops, "java" if a.java else "bedrock", a.refresh, names, out.notes))
        if a.trade:
            texts.append(data.trades(lang, a.trade, a.refresh, names, out.notes))
    except NetworkError as e:
        raise NetworkError(f"{e}\n合成/掉落/交易要联网查（以前查过的有 7 天缓存）；离线时可以看物品页：mcwiki 物品名 --offline")
    out.emit("\n\n".join(texts), a.max)
    return 0


def _not_found(e, zim):
    cands = offline.suggest(e.lang, e.title, extra=zim) if e.offline else pages.suggest(e.lang, e.title)
    if cands:
        return f"没有「{e.title}」这个页面。相近的页面：{'、'.join(cands)}"
    return f"没有「{e.title}」这个页面。试试 --search {e.title}" + ("，或者换英文名加 --en" if e.lang == "zh" else "")


def _header(page, lang):
    src = page.get("source")
    if src == "offline":
        ver = page["fetched"]
    else:
        ver = f"rev {page['revid']}，取于 {page['fetched']}" if page.get("revid") else page.get("fetched", "")
        if src == "stale":
            ver += f"；连不上 wiki，这是 {page.get('stale_days') or 0:.0f} 天前的缓存"
    head = f"【{page['title']}】{net.page_url(lang, page['title'])}  ({ver})"
    if page.get("redirected_from"):
        head += f"  ← 从「{page['redirected_from']}」重定向"
    return head


def cmd_page(a, lang, out):
    title = " ".join(a.page).strip()
    frag = None
    if "#" in title:
        title, frag = (x.strip() for x in title.split("#", 1))
    if not title:
        raise McwikiError("页名是空的")
    try:
        lang, page = pages.load_page(lang, title, offline_only=a.offline, to_zh=a.zh, refresh=a.refresh,
                                     zim=a.zim, notes=out.notes)
    except PageNotFound as e:
        raise McwikiError(_not_found(e, a.zim))
    secs = split_sections(page["html"], a.links, lang)
    out.flush_notes()
    print(_header(page, lang))
    frag = frag or page.get("fragment")
    if a.toc:
        out.emit(toc(secs))
    elif a.grep:
        out.emit(grep(secs, a.grep, a.context), a.max)
    elif a.all:
        out.emit(render(secs), a.max)
    elif a.section or frag:
        blocks, notes = pick(secs, (a.section or []) + ([frag] if frag else []))
        for n in notes:
            out.note(n)
        if not blocks:
            out.flush_notes()
            return 1
        out.emit("\n\n".join(render(b) for b in blocks), a.max)
    else:
        lead = render([secs[0]])
        out.emit(lead, a.max)
        t = toc(secs)
        print("\n目录（括号里是字数）：\n" + t if t else "\n（这一页没有分节）")
    return 0


def cmd_setup(a, out):
    if a.setup:
        assets.copy_from(a.setup)
    else:
        assets.download()
    return 0


def cmd_doctor(a, out):
    ok = True
    names = default_names()
    try:
        import bs4
        bs4v = bs4.__version__
    except Exception:  # pragma: no cover
        bs4v = "?"
    print(f"mcwiki {__version__}（Python {sys.version.split()[0]}，beautifulsoup4 {bs4v}）")
    print(f"数据目录：{config.home()}")
    size, n = cache.size()
    print(f"  缓存     {config.cache_dir()}（{n} 个文件，{size / 1e6:.1f} MB；可以随便删）")
    if names.available():
        src = assets.info()
        names.item_en("")  # 触发加载
        extra = f"；来源 {src['source']}，{src['date']}" if src else ""
        print(f"  名字表   ✓ {names.dir}{extra}")
    else:
        print("  名字表   ✗ 没有 → 运行 mcwiki --setup（不装也能用，但中文物品名查配方/离线转英文页名会差一些）")
    cat = offline.catalog(a.zim)
    if offline.libzim_ok():
        try:
            from importlib.metadata import version
            zv = version("libzim")
        except Exception:
            zv = "?"
        print(f"  libzim   ✓ {zv}")
    else:
        print('  libzim   – 没装（只有用离线包才需要：pip install "mcwiki-cli[offline]"）')
    if cat:
        for z in cat:
            if z["error"]:
                print(f"  离线包   ✗ {z['path']}：{z['error']}")
            else:
                print(f"  离线包   ✓ {z['path']}（{z['lang'] or '语言未知'}，{z['date']}，{z['entries']} 条）")
    else:
        print(f"  离线包   – 没有（可选）。放进 {os.path.join(config.home(), 'zim')} 或用 MCWIKI_ZIM_DIR 指定")
    print("网络：")
    reachable = 0
    for lang, url in net.SITES.items():
        t0 = time.time()
        try:
            d = net.api(lang, _retries=0, _timeout=15, action="query", meta="siteinfo", siprop="general|rightsinfo")
            gen, rights = d["query"]["general"], d["query"].get("rightsinfo", {})
            print(f"  {url.split('/')[2]:<20} ✓ {time.time() - t0:.1f} 秒（{gen.get('generator', '')}；内容许可 {rights.get('text', '?')}）")
            reachable += 1
        except McwikiError as e:
            print(f"  {url.split('/')[2]:<20} ✗ {e}")
    print(f"  User-Agent：{net.user_agent()}")
    if not reachable and not any(z["archive"] for z in cat):
        print("\n✗ 两个 wiki 都连不上，也没有离线包：现在只能查缓存里有的页面")
        ok = False
    elif not names.available():
        print("\n建议：运行 mcwiki --setup")
    else:
        print("\n✓ 一切正常")
    return 0 if ok else 1


def run(a, ap, out):
    if a.doctor:
        return cmd_doctor(a, out)
    if a.setup is not None:
        return cmd_setup(a, out)
    if a.en and a.zh:
        ap.error("--en 和 --zh 只能选一个")
    lang = "en" if a.en else "zh"
    if a.search:
        return cmd_search(a, lang, out)
    if a.recipe or a.drops or a.trade:
        return cmd_data(a, lang, out)
    if not a.page:
        ap.error("要给页名，或者 --search / --recipe / --drops / --trade（mcwiki -h 看用法）")
    return cmd_page(a, lang, out)


def main(argv=None):
    _fix_stdio()
    ap = build_parser()
    a = ap.parse_intermixed_args(argv)
    out = Out()
    try:
        return run(a, ap, out)
    except McwikiError as e:
        out.flush_notes()
        print(str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:  # mcwiki … | head
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass
        return 1
