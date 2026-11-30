"""取页面：在线（带缓存）→ 过期缓存 → 离线包，依次退。"""
import re
import time

from . import cache, config, net, offline
from .errors import McwikiError, NetworkError, PageNotFound
from .names import default as default_names
from .names import is_cjk


def norm_title(lang, t):
    t = re.sub(r"[\s_]+", " ", t).strip()
    return t[:1].upper() + t[1:] if lang == "en" else t


def _page_path(lang, title):
    return cache.path("pages", lang, cache.key(norm_title(lang, title)))


def fetch_page(lang, title, refresh=False):
    """在线取页面（渲染后的 HTML）。缓存 7 天；连不上网时有旧缓存就用旧缓存（page["stale"] 记着几天前的）"""
    p = _page_path(lang, title)
    cached, expired = cache.read(p, config.PAGE_TTL)
    if cached and not expired and not refresh:
        return {**cached, "source": "cache"}
    extra = {"variant": net.ZH_VARIANT} if lang == "zh" else {}
    try:
        d = net.api(lang, action="parse", page=title, prop="text|revid|langlinks", redirects=1,
                    disableeditsection=1, disablelimitreport=1, **extra)["parse"]
    except NetworkError:
        if cached:
            return {**cached, "source": "stale", "stale_days": cache.age_days(p)}
        raise
    redirects = d.get("redirects") or []
    page = {"title": d["title"], "revid": d.get("revid"), "html": d["text"],
            "langlinks": {ll["lang"]: ll["title"] for ll in d.get("langlinks", [])},
            "redirected_from": title if redirects else None,
            "fragment": next((r.get("tofragment") for r in redirects if r.get("tofragment")), None),
            "fetched": time.strftime("%Y-%m-%d %H:%M")}
    cache.write(p, page)
    if norm_title(lang, d["title"]) != norm_title(lang, title):  # 按真正的页名也存一份
        cache.write(_page_path(lang, d["title"]), {**page, "redirected_from": None, "fragment": None})
    return {**page, "source": "online"}


def langlink(src, title, dst, refresh=False):
    """src 语言的页面在 dst 语言里叫什么（跟着重定向）。没有对应页返回 None"""
    p = cache.path("langlinks", src, cache.key(norm_title(src, title), dst))
    cached, expired = cache.read(p, config.NOTES_TTL)
    if cached is not None and not expired and not refresh:
        return cached.get("title")
    params = {"variant": net.ZH_VARIANT} if src == "zh" else {}
    try:
        d = net.api(src, action="query", titles=title, redirects=1, prop="langlinks", lllang=dst, **params)
    except NetworkError:
        if cached is not None:
            return cached.get("title")
        raise
    pages = d.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or pages[0].get("invalid"):
        raise PageNotFound(title, src)
    links = pages[0].get("langlinks") or []
    found = links[0]["title"] if links else None
    cache.write(p, {"title": found, "via": pages[0].get("title")})
    return found


def resolve_title(lang, title, to_zh=False, refresh=False):
    """--en 时中文页名换成英文页；--zh 时英文页名换成中文页"""
    if lang == "en" and is_cjk(title):
        src = "zh"
    elif lang == "zh" and to_zh and not is_cjk(title):
        src = "en"
    else:
        return title
    t = langlink(src, title, lang, refresh)
    if not t:
        raise McwikiError(f"「{title}」没有对应的{'英文' if lang == 'en' else '中文'}页")
    return t


def suggest(lang, q, n=6):
    """页面不存在时给几个候选页名"""
    out = []
    try:
        o = net.api(lang, action="opensearch", search=q, limit=n, redirects="resolve")
        out += o[1] if isinstance(o, list) and len(o) > 1 else []
        s = net.api(lang, action="query", list="search", srsearch=q, srlimit=n, srprop="")
        out += [r["title"] for r in s["query"]["search"]]
    except McwikiError:
        pass
    return list(dict.fromkeys(out))[:n]


def search(lang, q, limit=12):
    """全文搜索，返回 {source, exact: [页名], hits: [(页名, 片段)], total}"""
    import html as htmlmod
    d = net.api(lang, action="query", list="search", srsearch=q, srlimit=limit, srprop="snippet|wordcount",
                srinfo="totalhits")
    o = net.api(lang, action="opensearch", search=q, limit=6, redirects="resolve")
    exact = o[1] if isinstance(o, list) and len(o) > 1 else []
    hits = []
    for r in d["query"]["search"]:
        snip = htmlmod.unescape(re.sub(r"<[^>]+>", "", r.get("snippet", ""))).replace("\n", " ")
        hits.append((r["title"], snip))
    return {"source": net.SITES[lang].replace("/api.php", ""), "exact": exact, "hits": hits,
            "total": d["query"].get("searchinfo", {}).get("totalhits", len(hits))}


# ---------- 离线 ----------
def offline_title(lang, title, extra=(), names=None):
    """要离线查时：有这个语言的包就直接用；中文页名但只有英文包 → 用名字表转成英文页名。返回 (lang, title, 提示)"""
    names = names or default_names()
    if offline.zim_for(lang, extra) and not (lang == "en" and is_cjk(title)):
        return lang, title, None
    if lang == "zh" and not is_cjk(title) and offline.zim_for("en", extra):
        return "en", title, None
    if offline.zim_for("en", extra):
        if not is_cjk(title):
            return "en", title, None
        en = names.title_en(title)
        if not en:
            hint = "" if names.available() else "（还没有游戏名字表，运行 mcwiki --setup 下载后能转换更多名字）"
            raise McwikiError(f"离线包只有英文版，不知道「{title}」的英文页名。直接写英文页名加 --en 试试，"
                              f"或者 --search 关键词{hint}")
        return "en", en, f"离线包只有英文版：「{title}」→「{en}」"
    offline.need(lang, extra)  # 报“没有离线包”
    raise McwikiError("没有离线包")


def load_page(lang, title, *, offline_only=False, to_zh=False, refresh=False, zim=(), notes=None):
    """取页面：在线 → 旧缓存 → 离线包。返回 (lang, page)。notes 是个 list，会往里放给人看的提示"""
    notes = notes if notes is not None else []
    if not offline_only:
        try:
            return lang, fetch_page(lang, resolve_title(lang, title, to_zh, refresh), refresh)
        except NetworkError as e:
            try:
                olang, otitle, hint = offline_title(lang, title, zim)
            except McwikiError as why:
                raise NetworkError(f"{e}\n离线包也用不上：{why}")
            if hint:
                notes.append(hint)
            notes.append(f"{e}；改用离线包 {offline.zim_for(olang, zim)[1]}")
            return olang, offline.fetch_page(olang, otitle, zim)
    olang, otitle, hint = offline_title(lang, title, zim)
    if hint:
        notes.append(hint)
    return olang, offline.fetch_page(olang, otitle, zim)
