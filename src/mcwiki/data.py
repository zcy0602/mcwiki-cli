"""wiki 的结构化数据（Bucket 扩展）：合成配方、生物掉落、村民交易。

查询语法：bucket("crafting_recipe").select(...).where("output","Golden Helmet").limit(200).run()
两边 wiki 的 Bucket 里物品名都是英文；中文名靠游戏名字表（names.py）互查，查不到再用中文 wiki 的语言链接。
"""
import html
import json
import re

from . import cache, config, net
from .errors import McwikiError, NetworkError
from .names import default as default_names
from .names import is_cjk


# ---------- 名字 ----------
class _Guess(str):
    """经中文 wiki 重定向猜出来的英文名（金头盔 → 盔甲 → Armor），不一定是这个物品本身"""
    redirect_to = ""


def to_en(name, names=None):
    """中文（或英文）物品名 → wiki 用的英文名。返回 (英文名, 说明或 None)。
    英文名是经重定向猜的话，返回的是 _Guess（查不到数据时 _check_guess 会报清楚的错）"""
    names = names or default_names()
    name = name.strip()
    if not is_cjk(name):
        return name, None
    en = names.item_en(name)
    if en:
        return en, None
    # 游戏里和 wiki 叫法不同（末影箱 / 末影箱子）：用中文 wiki 页面的英文语言链接
    try:
        d = net.api("zh", action="query", titles=name, redirects=1, prop="langlinks", lllang="en")
        page = d["query"]["pages"][0]
        if not page.get("missing") and page.get("langlinks"):
            en = page["langlinks"][0]["title"]
            if d["query"].get("redirects"):
                guess = _Guess(en)
                guess.redirect_to = page["title"]
                return guess, f"（「{name}」重定向到「{page['title']}」，用它的英文页名，可能不是这个物品本身）"
            return en, f"（经中文 wiki「{page['title']}」页的语言链接）"
    except McwikiError:
        pass
    raise McwikiError(_unknown(name, names))


def _unknown(name, names, why=""):
    close = names.similar(name)
    hint = "" if names.available() else "\n还没有游戏名字表：运行 mcwiki --setup 下载以后，中文物品名就能直接查。"
    return (f"不知道「{name}」的英文名{why}。" + (f"相近的：{'、'.join(close)}。" if close else "")
            + "可以直接写英文物品名（例如 --recipe \"Golden Helmet\"）。" + hint)


def _check_guess(name, en, rows, names):
    """猜出来的英文名查不到数据：多半是猜错了（金头盔 → Armor），报错比说“没有配方”诚实"""
    if not rows and isinstance(en, _Guess):
        raise McwikiError(_unknown(name, names, f"（中文 wiki 上它重定向到「{en.redirect_to}」，按 {en} 查不到）"))


class _Namer:
    """输出用的名字：中文模式把英文名换成中文，英文模式原样"""

    def __init__(self, lang, names):
        self.lang, self.names = lang, names

    def __call__(self, en_name):
        return en_name if self.lang == "en" else self.names.zh(en_name)


def wiki_plain(s):
    """去掉 wikitext 链接和 HTML，留可读文字"""
    s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", s or "")
    s = re.sub(r"<br\s*/?>", "；", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\{\|.*?\|\}", "（附表，见页面）", s, flags=re.S)
    return html.unescape(s).strip()


def render_notes(lang, texts):
    """一批 wikitext 备注交给 wiki 渲染一次（展开模板、繁转简、去掉 -{}- 和 ''斜体''），返回纯文本列表"""
    texts = [t or "" for t in texts]
    if not any(re.search(r"\[\[|\{\{|''|-\{|<|[一-鿿]", t) for t in texts):
        return [wiki_plain(t) for t in texts]
    p = cache.path("notes", lang, cache.key(lang, *texts))
    cached, expired = cache.read(p, config.NOTES_TTL)
    if cached is not None and not expired and len(cached) == len(texts):
        return cached
    joined = "".join(f"\n\n<div>@@{i}@@</div>\n\n{t}" for i, t in enumerate(texts))
    params = {"action": "parse", "text": joined, "contentmodel": "wikitext", "prop": "text",
              "disablelimitreport": 1, "title": "API"}
    if lang == "zh":
        params["variant"] = net.ZH_VARIANT
    try:
        h = net.api(lang, _post=True, **params)["parse"]["text"]
    except McwikiError:
        return cached if cached is not None and len(cached) == len(texts) else [wiki_plain(t) for t in texts]
    h = re.sub(r"<br\s*/?>|</p>|</li>|</tr>", "；", h)
    plain = html.unescape(re.sub(r"<[^>]+>", "", h))
    parts = re.split(r"@@(\d+)@@", plain)
    res = [""] * len(texts)
    for i in range(1, len(parts) - 1, 2):
        res[int(parts[i])] = re.sub(r"[；\s]+$", "", re.sub(r"^[；\s]+", "", re.sub(r"\s*\n\s*", " ", parts[i + 1])))
    cache.write(p, res)
    return res


# ---------- 查询 ----------
def bucket(lang, table, fields, where_field, value, refresh=False, notes=None):
    v = value.replace("\\", "\\\\").replace('"', '\\"')
    sel = ",".join(f'"{f}"' for f in fields)
    q = f'bucket("{table}").select({sel}).where("{where_field}","{v}").limit(200).run()'
    p = cache.path("bucket", lang, cache.key(q))
    cached, expired = cache.read(p, config.PAGE_TTL)
    if cached is not None and not expired and not refresh:
        return cached
    try:
        rows = net.api(lang, action="bucket", query=q).get("bucket", [])
    except NetworkError as e:
        if cached is not None:
            if notes is not None:
                notes.append(f"{e}；用的是 {cache.age_days(p):.0f} 天前的缓存")
            return cached
        raise
    cache.write(p, rows)
    return rows


def _alts(s):
    return [x.strip() for x in (s or "").split(";") if x.strip()]


def _count(s):
    m = re.fullmatch(r"(.+?),\s*(\d+)", s.strip())
    return (m.group(1), int(m.group(2))) if m else (s.strip(), 1)


# ---------- 合成 ----------
CELLS = [f"{c}{r}" for r in "123" for c in "ABC"]


def recipe(lang, name, refresh=False, names=None, notes=None):
    names = names or default_names()
    zh = _Namer(lang, names)
    en, via = to_en(name, names)
    rows = bucket(lang, "crafting_recipe", ["page_name", "type", "json"], "output", en, refresh, notes)
    _check_guess(name, en, rows, names)
    out = [f"合成「{zh(en)}」（{en}）" + (via or "")]
    if not rows:
        out.append(f"  没有合成配方。可能是锻造、烧炼、酿造、交易或只能在世界里找到："
                   f"看 mcwiki {name} -s 获取（英文页 -s Obtaining），或 --grep 锻造|烧炼")
        return "\n".join(out)
    seen = set()
    for r in rows:
        j = json.loads(r["json"])
        outs = [_count(o) for o in _alts(j.get("Output"))]
        idx = next((i for i, (o, _) in enumerate(outs) if o == en), 0)
        n_out = outs[idx][1] if outs else 1
        grid = {}
        for c in CELLS:
            alts = _alts(j.get(c))
            if not alts:
                continue
            if len(alts) == len(outs) and len(outs) > 1:  # 一种原料对应一种产物（各色羊毛 → 各色床）
                grid[c] = zh(alts[idx])
            else:
                grid[c] = "/".join(zh(a) for a in alts)
        key = (tuple(sorted(grid.items())), n_out, bool(j.get("shapeless")))
        if key in seen:
            continue
        seen.add(key)
        head = f"- 【{r.get('page_name', '')}】×{n_out}" + ("（无序合成）" if j.get("shapeless") else "")
        desc = wiki_plain(j.get("description"))
        out.append(head + (f"  {desc}" if desc else ""))
        if j.get("shapeless"):
            cnt = {}
            for c in CELLS:
                if c in grid:
                    cnt[grid[c]] = cnt.get(grid[c], 0) + 1
            out.append("    " + " + ".join(f"{k}×{v}" if v > 1 else k for k, v in cnt.items()))
        else:
            rws = [r_ for r_ in "123" if any(f"{c}{r_}" in grid for c in "ABC")]
            cols = [c for c in "ABC" if any(f"{c}{r_}" in grid for r_ in "123")]
            for r_ in rws:
                out.append("    | " + " | ".join(grid.get(f"{c}{r_}", "·") for c in cols) + " |")
    return "\n".join(out)


# ---------- 掉落 ----------
def _pct(x):
    if not x or not x.get("denominator"):
        return "?"
    return f"{100 * x['numerator'] / x['denominator']:.3g}%"


def drops(lang, name, edition="bedrock", refresh=False, names=None, notes=None):
    names = names or default_names()
    zh = _Namer(lang, names)
    en, via = to_en(name, names)
    rows = bucket(lang, "droptable", ["page_name", "json"], "item", en, refresh, notes)
    _check_guess(name, en, rows, names)
    out = [f"哪些生物会掉「{zh(en)}」（{en}，{'基岩版' if edition == 'bedrock' else 'Java版'}）" + (via or "")]
    if not rows:
        out.append("  掉落表里没有（宝箱战利品不在这张表里，去看结构页面的“战利品”一节）")
        return "\n".join(out)
    items = []
    for r in rows:
        j = json.loads(r["json"])
        ed = j.get(edition) or {}
        tag = "" if ed else f"（没有{'基岩版' if edition == 'bedrock' else 'Java版'}数据，下面是另一版的）"
        if not ed:
            ed = j.get("java" if edition == "bedrock" else "bedrock") or {}
        levels = [ed[k] for k in sorted(ed, key=lambda k: int(k) if str(k).isdigit() else 99) if isinstance(ed[k], dict)]
        if not levels:
            continue
        qty = html.unescape(levels[0].get("quantitytext", ""))
        chances = " / ".join(_pct(lv.get("dropchance")) for lv in levels)
        line = f"- {r['page_name']}{tag}：{qty} 个，概率 {chances}" + ("（抢夺 0/I/II/III）" if len(levels) > 1 else "")
        texts = [n.get("content", "") for n in (j.get("notes") or {}).values() if n.get("content")]
        items.append((line, texts))
    rendered = iter(render_notes(lang, [n for _, ns in items for n in ns]))
    for line, ns in items:
        txt = [next(rendered) for _ in ns]
        out.append(line + ("；" + "；".join(t for t in txt if t) if any(txt) else ""))
    return "\n".join(out)


# ---------- 交易 ----------
def _trade_line(j, zh):
    prof = j.get("profession_i18n") or zh(j.get("profession", ""))
    lvl = j.get("level_i18n") or j.get("level", "")
    want = f"{j.get('wanted_quant', '')} {zh(j.get('wanted_item', ''))}".strip()
    if j.get("wanted_item_2"):
        want += f" + {j.get('wanted_quant_2', '')} {zh(j['wanted_item_2'])}".rstrip()
    give = f"{j.get('given_quant', '')} {zh(j.get('given_item', ''))}".strip()
    extra = [f"基岩版出现概率 {j['bedrock_probability']}" if j.get("bedrock_probability") else "",
             f"最多 {j['max_trades']} 次" if j.get("max_trades") else "",
             f"村民经验 +{j['villager_xp_gain']}" if j.get("villager_xp_gain") else ""]
    extra = "，".join(e for e in extra if e)
    note = j.get("given_note_text") or j.get("wanted_note_text") or ""
    return f"- {prof}·{lvl}：{want} → {give}" + (f"（{extra}）" if extra else ""), note


def trades(lang, name, refresh=False, names=None, notes=None):
    names = names or default_names()
    zh = _Namer(lang, names)
    en, via = to_en(name, names)
    fields = ["page_name", "json"]
    sell = bucket(lang, "trade", fields, "given_item", en, refresh, notes)
    buy = bucket(lang, "trade", fields, "wanted_item", en, refresh, notes)
    _check_guess(name, en, sell + buy, names)
    out = [f"村民/流浪商人交易里的「{zh(en)}」（{en}）" + (via or "")]
    groups = []
    for title, rows in ((f"村民给出「{zh(en)}」（你拿别的去换）", sell), (f"村民收「{zh(en)}」（你拿它去换别的）", buy)):
        lines, seen = [], set()
        for r in rows:
            line, note = _trade_line(json.loads(r["json"]), zh)
            if (line, note) not in seen:
                seen.add((line, note))
                lines.append((line, note))
        groups.append((title, lines))
    texts = sorted({n for _, ls in groups for _, n in ls if n})
    rendered = dict(zip(texts, render_notes(lang, texts)))
    for title, lines in groups:
        out.append(f"{title}：" + ("无" if not lines else ""))
        last = None
        for line, note in lines:
            out.append(line)
            if note and note != last:  # 同样的备注只写一次
                out.append(f"    注：{rendered.get(note, '')[:400]}")
            last = note or last
    return "\n".join(out)
