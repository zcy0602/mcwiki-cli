"""离线包（Kiwix .zim，mwoffliner 抓的 minecraft.wiki）。要装 libzim：pip install "mcwiki-cli[offline]"。

离线包的 HTML 和在线 API 返回的结构一样（.mw-parser-output + mw-heading），清理/分节代码通用；链接是相对路径。
"""
import glob
import html as htmlmod
import os
import re

from . import config
from .errors import McwikiError, PageNotFound

try:
    from libzim.reader import Archive
    from libzim.search import Query, Searcher
    from libzim.suggestion import SuggestionSearcher
    HAVE_LIBZIM = True
except ImportError:
    HAVE_LIBZIM = False

_cache = {}


def libzim_ok():
    return HAVE_LIBZIM


def _zim_files(extra=()):
    files = []
    for p in config.zim_paths(extra):
        if os.path.isfile(p) and p.lower().endswith(".zim"):
            files.append(p)
        elif os.path.isdir(p):
            files += sorted(glob.glob(os.path.join(p, "*.zim")))
    return list(dict.fromkeys(files))


def catalog(extra=()):
    """找到的离线包：[{path, lang, date, title, entries, error}]"""
    key = tuple(extra)
    if key in _cache:
        return _cache[key]
    out = []
    files = _zim_files(extra)
    if files and not libzim_ok():
        out = [{"path": f, "lang": "", "date": "", "title": "", "entries": 0, "archive": None,
                "error": "没装 libzim"} for f in files]
        _cache[key] = out
        return out
    for f in files:
        info = {"path": f, "lang": "", "date": "", "title": "", "entries": 0, "archive": None, "error": ""}
        try:
            z = Archive(f)

            def meta(k):
                return bytes(z.get_metadata(k)).decode("utf-8", "replace") if k in z.metadata_keys else ""
            info.update(archive=z, date=meta("Date"), title=meta("Title"), entries=z.article_count,
                        lang={"eng": "en", "zho": "zh", "chi": "zh"}.get(meta("Language").split(",")[0], ""))
        except Exception as e:  # 文件坏了、没下完
            info["error"] = str(e) or type(e).__name__
        out.append(info)
    _cache[key] = out
    return out


def zim_for(lang, extra=()):
    """这个语言日期最新的离线包，返回 (Archive, 日期) 或 None"""
    best = None
    for z in catalog(extra):
        if z["archive"] is not None and z["lang"] == lang and (best is None or z["date"] > best[1]):
            best = (z["archive"], z["date"])
    return best


def need(lang, extra=()):
    zd = zim_for(lang, extra)
    if zd:
        return zd
    name = "英文" if lang == "en" else "中文"
    if any(z["error"] == "没装 libzim" for z in catalog(extra)):
        raise McwikiError('找到了离线包，但没装 libzim：pip install "mcwiki-cli[offline]"（或 pip install libzim）')
    raise McwikiError(f"没有{name}离线包。下载方法见 README，放进 {os.path.join(config.home(), 'zim')} "
                      f"或者用 MCWIKI_ZIM_DIR / --zim 指定")


def _entry(z, title):
    """按页名找条目：先精确路径，再用标题索引（大小写不同、空格下划线这类）"""
    t = re.sub(r"[\s_]+", " ", title).strip()
    for p in ((t[:1].upper() + t[1:]).replace(" ", "_"), t.replace(" ", "_")):
        if p and z.has_entry_by_path(p):
            return z.get_entry_by_path(p)
    for p in _suggest_paths(z, t, 5):
        if p.replace("_", " ").lower() == t.lower():
            return z.get_entry_by_path(p)
    return None


def fetch_page(lang, title, extra=()):
    z, date = need(lang, extra)
    e = _entry(z, title)
    if e is None:
        raise PageNotFound(title, lang, offline=True)
    redirected = False
    for _ in range(5):
        if not e.is_redirect:
            break
        e, redirected = e.get_redirect_entry(), True
    html = bytes(e.get_item().content).decode("utf-8", "replace")
    return {"title": e.title, "revid": None, "html": html, "langlinks": {},
            "redirected_from": title if redirected else None, "fragment": None,
            "fetched": f"离线包 {date}", "source": "offline"}


def _call(obj, snake, camel, *args):
    """libzim 4.x 是 snake_case（get_results），3.x 是 camelCase（getResults）"""
    fn = getattr(obj, snake, None) or getattr(obj, camel)
    return fn(*args)


def _suggest_paths(z, q, n):
    return [str(p) for p in _call(SuggestionSearcher(z).suggest(q), "get_results", "getResults", 0, n)]


def _fulltext(z, q, n):
    """全文搜索，返回 ([(页名, 片段)], 估计总数)。4.x 的结果带标题和片段，3.x 只给路径"""
    if hasattr(z, "has_fulltext_index") and not z.has_fulltext_index:
        return [], 0
    res = Searcher(z).search(Query().set_query(q))
    total = _call(res, "get_estimated_matches", "getEstimatedMatches")
    hits = []
    for r in _call(res, "get_results", "getResults", 0, n):
        if isinstance(r, str):
            e = z.get_entry_by_path(r)
            hits.append((e.title, _snippet(e, q)))
        else:
            snip = htmlmod.unescape(re.sub(r"<[^>]+>", "", r.snippet or "")).replace("\n", " ")
            hits.append((r.title, snip))
    return hits, total


def suggest(lang, q, n=6, extra=()):
    zd = zim_for(lang, extra)
    if not zd:
        return []
    out = [p.replace("_", " ") for p in _suggest_paths(zd[0], q, n)]
    out += [t for t, _ in _fulltext(zd[0], q, n)[0]]
    return list(dict.fromkeys(out))[:n]


def search(lang, q, limit=12, extra=()):
    """返回 {source, exact: [页名], hits: [(页名, 片段)], total}"""
    z, date = need(lang, extra)
    exact = [p.replace("_", " ") for p in _suggest_paths(z, q, 6)]
    hits, total = _fulltext(z, q, limit)
    return {"source": f"离线包 {date}", "exact": exact, "hits": hits, "total": total}


def _snippet(entry, q, width=110):
    """libzim 3.x 的搜索结果没有片段，自己从正文里截一段"""
    try:
        html = bytes(entry.get_item().content).decode("utf-8", "replace")
    except Exception:
        return ""
    body = html.split('class="mw-parser-output"', 1)[-1]
    text = htmlmod.unescape(re.sub(r"\s+", " ", re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", body, flags=re.S)))
    words = [w for w in re.split(r"\s+", q) if w]
    m = None
    for w in words:
        m = re.search(re.escape(w), text, re.I)
        if m:
            break
    start = max(0, m.start() - 30) if m else 0
    return text[start:start + width].strip()
