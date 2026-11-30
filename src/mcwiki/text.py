"""wiki 页面 HTML → 纯文本。

两步：
1. clean()：删掉导航框、图标、脚注、给计算器用的 JSON……；表格压成“| 格 | 格 |”的行，合成格/熔炉这类游戏界面控件
   写成一行字（〔合成：aaa/abb/bb·（a=…，b=…） ⇒ 产物〕）。
2. to_text()：剩下的 HTML 按块输出（段落之间空一行，列表“- ”，定义列表缩进两格）。
"""
import re
import urllib.parse

from bs4 import BeautifulSoup, NavigableString, Tag

try:  # 注释、CDATA、DOCTYPE 这类“字符串”不是正文
    from bs4.element import PreformattedString as _NotText
except ImportError:  # pragma: no cover - 很老的 bs4
    from bs4 import Comment as _NotText

# ---------- 要删的东西 ----------
DROP = [
    "style", "script", "link", "noscript", "#toc", ".toc", ".navbox", ".navbox-wrapper", ".mw-editsection",
    "sup.reference", ".mw-references-wrap", "ol.references", ".noprint", ".mw-empty-elt", ".sprite",
    ".invslot-item-image", "audio", "video", ".mw-cite-backlink", ".load-page", ".msgbox-icon",
    ".infobox-imagearea", ".infobox-invimages", ".gallery", "ul.gallery", ".mw-gallery-traditional",
    # 英文 wiki 给交互计算器/版本历史用的 JSON（和页面上的静态表是同一份数据）
    "pre.history-json", "pre.chestcontents-json", 'pre[class*="-json"]',
    '.searchaux[style*="display:none"]',  # 注意 .searchaux 本身不能整个删：提示框、“主条目/参见”都带这个 class
    ".mobileonly",                        # 手机版重复的一份提示框
    ".mcw-calc",                          # “正在加载互动小工具”
    ".mw-collapsible-toggle",
]
BLOCK = {"p", "div", "li", "dd", "dt", "ul", "ol", "dl", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
         "blockquote", "center", "section", "pre", "figure", "figcaption", "hr", "caption", "tbody", "thead",
         "tfoot", "article", "aside", "header", "footer", "nav", "main", "details", "summary", "form",
         "fieldset", "address"}
CJK = r"一-鿿"
_SUP = str.maketrans("0123456789+-=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾")
_SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def is_text(node):
    return isinstance(node, NavigableString) and not isinstance(node, _NotText)


# ---------- 表格单元格 ----------
def cell_text(el):
    """单元格文字：行内元素直接连起来，块级元素和 <br> 之间用“；”"""
    parts = []

    def walk(n):
        for c in n.children:
            if is_text(c):
                parts.append(str(c))
            elif not isinstance(c, Tag):
                continue
            elif c.name == "br":
                parts.append("\x00")
            elif c.name == "pre":
                parts.append("\x00" + c.get_text().replace("\n", "\x00") + "\x00")
            elif c.name in ("sup", "sub"):  # 质因数 2²×13 不能变成 22×13
                inner = re.sub(r"\s+", " ", c.get_text())
                parts.append(script_text(inner, _SUP if c.name == "sup" else _SUB, "^" if c.name == "sup" else "_"))
            else:
                blk = c.name in BLOCK
                if blk:
                    parts.append("\x00")
                walk(c)
                if blk:
                    parts.append("\x00")

    walk(el)
    s = re.sub(r"[ \t\r\n ]+", " ", "".join(parts))
    s = re.sub(r" ?\x00[\x00 ]*", "；", s).strip("； ")
    return re.sub(r"([：:])；", r"\1", s)


def _span(cell, attr):
    try:
        return max(1, min(int(re.sub(r"\D", "", cell.get(attr, "1")) or 1), 100))
    except ValueError:
        return 1


def flatten_table(table):
    """表格 → 一行一行的“| 格 | 格 |”。合并单元格展开成网格，多层表头合成一行（“堆叠数·3-4×”），
    只有一个值的表头行当标题（【…】），去掉全空的列和重复的列。
    表头的 colspan 复制到每一列；数据格的 colspan 只放在第一列，rowspan 往下复制。"""
    grid, header_flags, pending = [], [], {}  # pending: 列 → [剩余行数, 文本]
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue
        cells = tr.find_all(["th", "td"], recursive=False)
        row, col = [], 0

        def fill_pending():
            nonlocal col
            while col in pending:
                row.append(pending[col][1])
                pending[col][0] -= 1
                if pending[col][0] == 0:
                    del pending[col]
                col += 1

        row_is_header = bool(cells) and all(c.name == "th" for c in cells)
        for c in cells:
            fill_pending()
            text = cell_text(c)
            cs, rs = _span(c, "colspan"), _span(c, "rowspan")
            for k in range(cs):
                v = text if (k == 0 or row_is_header) else ""
                row.append(v)
                if rs > 1:
                    pending[col] = [rs - 1, v]
                col += 1
        fill_pending()
        if any(row):
            grid.append(row)
            header_flags.append(row_is_header)
    if not grid:
        return ""
    width = max(len(r) for r in grid)
    grid = [r + [""] * (width - len(r)) for r in grid]

    n_head = 0
    while n_head < len(grid) and header_flags[n_head]:
        n_head += 1
    if n_head == len(grid):  # 整张表都是 th（比如目录表），就按行输出
        n_head = 0
    captions, head_rows = [], []
    for r in grid[:n_head]:
        (captions if len({v for v in r if v}) <= 1 else head_rows).append(r)
    body = grid[n_head:]
    labels = []
    for j in range(width):
        parts = []
        for r in head_rows:
            if r[j] and r[j] not in parts:
                parts.append(r[j])
        labels.append("·".join(parts))
    keep = [j for j in range(width) if any(r[j] for r in body)] if body else list(range(width))
    # 表头一样、每行内容也一样（或空）的相邻列只留一列（图标列 + 名字列这种）；纯数字的列不合并
    dedup = []
    for j in keep:
        if (dedup and labels[j] == labels[dedup[-1]] and any(re.search(rf"[A-Za-z{CJK}]", r[j]) for r in body)
                and all(r[j] in ("", r[dedup[-1]]) for r in body)):
            continue
        dedup.append(j)
    keep = dedup
    caption = table.find("caption", recursive=False)
    out = [f"【{cell_text(caption)}】"] if caption is not None and cell_text(caption) else []
    out += [f"【{v}】" for r in captions for v in dict.fromkeys(x for x in r if x)]
    if head_rows:
        out.append("| " + " | ".join(labels[j] for j in keep) + " |")
    for i, r in enumerate(body):
        if header_flags[n_head + i] and len({v for v in r if v}) == 1:  # 表中间的分组标题行
            out.append(f"【{next(v for v in r if v)}】")
            continue
        out.append("| " + " | ".join(r[j] for j in keep) + " |")
    return "\n".join(out)


# ---------- 游戏界面控件 ----------
MCUI_NAME = {"Crafting_Table": ("合成", "Crafting"), "Furnace": ("熔炉", "Furnace"), "Blast_Furnace": ("高炉", "Blast furnace"),
             "Smoker": ("烟熏炉", "Smoker"), "Smithing_Table": ("锻造台", "Smithing"), "Brewing_Stand": ("酿造台", "Brewing"),
             "Stonecutter": ("切石机", "Stonecutter"), "Anvil": ("铁砧", "Anvil"), "Grindstone": ("砂轮", "Grindstone"),
             "Loom": ("织布机", "Loom"), "Crafter": ("合成器", "Crafter")}


def _slot(sl):
    """一个格子：轮播的备选物品用 / 连起来，太多就截断"""
    names = []
    for it in sl.select(".invslot-item"):
        t = it.get("title") or ""
        n = re.sub(r"&[0-9a-fk-or]", "", re.split(r"&/", t)[0]).strip()
        if not n:  # 英文 wiki 的名字在里层 span/a 的 title 上
            a = it.find(attrs={"title": True})
            n = (a.get("title") if a else "") or ""
        size = it.select_one(".invslot-stacksize")
        if n:
            n += f"×{size.get_text(strip=True)}" if size and size.get_text(strip=True) not in ("", "1") else ""
            if n not in names:
                names.append(n)
    if len(names) > 6:
        return "/".join(names[:4]) + f"/…共{len(names)}种"
    return "/".join(names)


def mcui_text(ui, lang):
    """游戏界面控件（合成格、熔炉、锻造台…）→ 一行字。合成格写成形状 + 图例：aaa/abb/bb·（a=下界合金碎片，b=金锭）"""
    kind = next((c[5:] for c in ui.get("class", []) if c.startswith("mcui-")), "")
    label = MCUI_NAME.get(kind, (kind, kind))[0 if lang == "zh" else 1]
    outs = list(ui.select(".mcui-output .invslot"))
    rows = ui.select(".mcui-input .mcui-row")
    if rows:
        grid = [[_slot(s) for s in r.select(".invslot")] for r in rows]
        grid = [r for r in grid if any(r)]
        width = max((len(r) for r in grid), default=0)
        cols = [j for j in range(width) if any(j < len(r) and r[j] for r in grid)]
        letters, legend = {}, []
        for r in grid:
            for v in r:
                if v and v not in letters:
                    letters[v] = "abcdefghi"[len(letters)]
                    legend.append(f"{letters[v]}={v}")
        shape = "/".join("".join(letters.get(r[j], "·") if j < len(r) else "·" for j in cols) for r in grid)
        body = f"{shape}（{'，'.join(legend)}）" if legend else ""
    else:
        slots = [s for s in ui.select(".invslot") if "invslot-plain" not in (s.get("class") or []) and s not in outs]
        if not outs and kind == "Smithing_Table" and len(slots) > 1:  # 锻造台没有 mcui-output，最后一格是产物
            outs, slots = [slots[-1]], slots[:-1]
        if not outs and kind not in MCUI_NAME:  # 物品栏展示这类，只是一排物品
            items = [v for v in (_slot(x) for x in slots) if v]
            more = f"…共{len(items)}格" if len(items) > 12 else ""
            return f"〔{'物品' if lang == 'zh' else 'Items'}：{'、'.join(items[:12])}{more}〕" if items else ""
        parts = []
        for s in slots:
            v = _slot(s)
            if not v:
                continue
            prev = s.find_previous_sibling()
            while prev is not None and "searchaux" in (prev.get("class") or []):
                prev = prev.find_previous_sibling()
            is_fuel = prev is not None and "mcui-fuel" in (prev.get("class") or [])
            parts.append(("燃料 " if lang == "zh" else "fuel ") + v if is_fuel else v)
        body = " + ".join(parts)
    out = " / ".join(v for v in (_slot(s) for s in outs) if v)
    if kind == "Brewing_Stand":  # 酿造台下面三格是放进去的药水，产物写在表格里
        return f"〔{label}：{out} + {body}〕" if (body or out) else ""
    return f"〔{label}：{body} ⇒ {out}〕" if (body or out) else ""


# ---------- 清理 ----------
def _link_target(href):
    """在线是 /w/页名；离线包是相对路径（页名 或 ./页名）；外链、锚点、上级目录不算"""
    if href.startswith("/w/"):
        return href[3:]
    if href.startswith("./"):
        return href[2:]
    if href and not re.match(r"^(\w+:|#|/|\.\.)", href):
        return href
    return ""


def clean(soup, keep_links=False, lang="zh"):
    # 视频和 iframe 先换成一行字（以前交给 pandoc 时它会联网下载 iframe 里的页面）
    for fig in soup.select("figure.embedvideo, .embedvideo"):
        ifr = fig.find("iframe")
        src = (ifr.get("src") if ifr else "") or fig.get("data-service", "")
        vid = re.search(r"/embed/([\w-]+)", src or "")
        label = f"〔视频：{fig.get('data-service', '')} {vid.group(1) if vid else ''}〕".replace("  ", " ")
        fig.replace_with(NavigableString(label))
    # 图片框（<figure typeof="mw:File/Thumb">）：图片看不到，只剩一句“××的界面”这种说明，没用
    for el in soup.find_all(["iframe", "embed", "object", "figure"]):
        el.decompose()
    for ui in soup.select(".mcui"):  # 要在删图标之前做，物品名在图标的 title 上
        ui.replace_with(NavigableString(mcui_text(ui, lang)))
    for sel in DROP:
        for el in soup.select(sel):
            el.decompose()
    # 勾叉格（class tc-yes/tc-no/tc-partial）换成符号，图标本身不要
    for cls, mark in (("tc-yes", "✓"), ("tc-no", "✗"), ("tc-partial", "~")):
        for c in soup.select(f".{cls}"):
            for img in c.find_all("img"):
                img.decompose()
            c.insert(0, NavigableString(mark + " "))
    # 图标换成短 alt（例如 ♥）；表格里只有图标没有字的格子，换成外层链接的 title（例如 头盔）；其余删掉
    icon_only = {id(c) for c in soup.find_all(["td", "th"]) if c.find("img") and not c.get_text(strip=True)}
    for img in soup.find_all("img"):
        alt = (img.get("alt") or "").strip()
        a, cell = img.find_parent("a"), img.find_parent(["td", "th"])
        if alt and len(alt) <= 6:
            img.replace_with(NavigableString(alt))
        elif a is not None and a.get("title") and cell is not None and id(cell) in icon_only:
            img.replace_with(NavigableString(a["title"]))
        else:
            img.decompose()
    for a in soup.find_all("a"):
        target = _link_target(a.get("href", ""))
        if keep_links and target:
            a.insert_after(NavigableString(f"〔{urllib.parse.unquote(target.split('#')[0])}〕"))
        a.unwrap()
    # 公式：留 TeX（$…$），MathML 本身没法读
    for m in soup.find_all("math"):
        m.replace_with(NavigableString(math_tex(m)))
    # 表格压成行；里层的表先处理
    for table in reversed(soup.find_all("table")):
        pre = soup.new_tag("pre")
        pre.string = flatten_table(table)
        table.replace_with(pre)
    return soup


def math_tex(m):
    """公式 → 一行字。页面里有 TeX 源码（annotation/alttext）就用 TeX（写成 $…$）；
    minecraft.wiki 给的是 MathJax 生成的纯 MathML，就转成线性写法：min{2(h − 1), 40}、armorPoints/5、x²"""
    ann = m.find("annotation", attrs={"encoding": "application/x-tex"})
    tex = ((ann.get_text() if ann is not None else "") or m.get("alttext") or "").strip()
    if tex:
        mm = re.fullmatch(r"\{\\displaystyle\s*(.*)\}", tex, flags=re.S)
        return f"${(mm.group(1) if mm else tex).strip()}$"
    return _mml(m).strip()


_BINOPS = set("=+−-×÷≥≤<>≠≈⋅·→⇒±∓∈∉⊂⊆∪∩∧∨%")
_INVISIBLE = dict.fromkeys(map(ord, "⁡⁢⁣⁤​"), None)


def _simple(s):
    return bool(re.fullmatch(rf"[\w.{CJK}′″]+", s))


def _wrap(s):
    s = s.strip()
    return s if _simple(s) else f"({s})"


def _mml(el):
    import unicodedata
    if is_text(el):
        return str(el)
    if not isinstance(el, Tag):
        return ""
    name = el.name
    kids = [c for c in el.children if isinstance(c, Tag)]
    if name in ("mi", "mn", "mtext", "ms"):
        return unicodedata.normalize("NFKC", el.get_text()).translate(_INVISIBLE)
    if name == "mo":
        t = unicodedata.normalize("NFKC", el.get_text()).translate(_INVISIBLE).strip()
        t = {"-": "−", "*": "×"}.get(t, t)
        if t in _BINOPS:
            return f" {t} "
        return t + " " if t in (",", ";") else t
    if name == "mspace":
        return " "
    if name in ("mphantom", "annotation", "annotation-xml", "none", "mprescripts"):
        return ""
    if name == "mfrac" and len(kids) == 2:
        return f"{_wrap(_mml(kids[0]))}/{_wrap(_mml(kids[1]))}"
    if name in ("msup", "mover") and len(kids) == 2:
        base, sup = _mml(kids[0]).strip(), _mml(kids[1]).strip()
        if name == "mover" and sup in ("¯", "‾", "^", "~", "˙", "→", "^"):  # 上划线、帽子这类修饰
            return base
        if sup and all(ord(ch) in _SUP for ch in sup):
            return base + sup.translate(_SUP)
        return f"{base}^{_wrap(sup)}"
    if name in ("msub", "munder") and len(kids) == 2:
        base, sub = _mml(kids[0]).strip(), _mml(kids[1]).strip()
        return f"{base}_{_wrap(sub)}"
    if name in ("msubsup", "munderover") and len(kids) == 3:
        base, sub, sup = (_mml(k).strip() for k in kids)
        return f"{base}_{_wrap(sub)}^{_wrap(sup)}"
    if name == "msqrt":
        return f"√{_wrap(''.join(_mml(k) for k in kids))}"
    if name == "mroot" and len(kids) == 2:
        return f"{_wrap(_mml(kids[0]))}^(1/{_mml(kids[1]).strip()})"
    if name == "mfenced":
        sep = el.get("separators", ",").strip() or ","
        return el.get("open", "(") + f"{sep[0]} ".join(_mml(k).strip() for k in kids) + el.get("close", ")")
    if name == "mtable":
        rows = []
        for tr in kids:
            cells = [c for c in tr.children if isinstance(c, Tag)] if tr.name in ("mtr", "mlabeledtr") else [tr]
            rows.append(", ".join(re.sub(r"\s+", " ", _mml(c)).strip().rstrip(",;").strip() for c in cells))
        return " " + "; ".join(rows) + " "
    out = "".join(_mml(c) for c in el.children)  # mrow、mstyle、semantics、math……
    return re.sub(r" {2,}", " ", out) if name == "math" else out


# ---------- HTML → 文本 ----------
_BR = "\x01"


def script_text(t, table, mark):
    """上下标：数字和正负号换成 Unicode（3²、H₂O），[仅Java版] 这类标记原样，其余写成 ^(…)/_(…)"""
    t = t.strip()
    if not t:
        return ""
    if t.startswith("[") or t.endswith("]"):  # 有的页面写成 <sup>[discuss</sup><sup>]</sup>
        return t
    if all(ord(ch) in table for ch in t):
        return t.translate(table)
    return f"{mark}({t})"
_TRANSPARENT_BLOCK = BLOCK - {"li", "dd", "dt", "ul", "ol", "dl", "blockquote", "pre", "hr", "table", "tr"}


class _Writer:
    """按块收集文本：inline 片段攒在 buf 里，遇到块级元素就把 buf 收成一段"""

    def __init__(self):
        self.blocks, self.buf = [], []

    def flush(self):
        if not self.buf:
            return
        s = re.sub(r"[ \t\r\n\f\v]+", " ", "".join(self.buf))
        lines = [ln.strip(" ") for ln in s.split(_BR)]
        while lines and not lines[-1]:
            lines.pop()
        while lines and not lines[0]:
            lines.pop(0)
        if any(lines):
            self.blocks.append("\n".join(lines))
        self.buf = []

    def walk(self, node):
        for c in node.children:
            if is_text(c):
                self.buf.append(str(c))
            elif isinstance(c, Tag):
                self.element(c)

    def element(self, el):
        name = el.name
        if name == "br":
            self.buf.append(_BR)
        elif name in ("ul", "ol"):
            self.flush()
            self.blocks.append(self.list_block(el))
        elif name == "dl":
            self.flush()
            self.dl(el)
        elif name == "blockquote":
            self.flush()
            inner = _render_children(el)
            if inner:
                self.blocks.append(_indent(inner, "  "))
        elif name == "pre":
            self.flush()
            txt = el.get_text().strip("\n")
            if txt.strip():
                self.blocks.append(txt)
        elif name == "hr":
            self.flush()
            self.blocks.append("---")
        elif name in ("table", "tr"):  # clean() 已经把表格换掉了；万一漏了就按单元格取字
            self.flush()
            t = cell_text(el)
            if t:
                self.blocks.append(t)
        elif name in ("li", "dd", "dt"):  # 不在列表里的列表项
            self.flush()
            self.walk(el)
            self.flush()
        elif name in _TRANSPARENT_BLOCK:
            self.flush()
            self.walk(el)
            self.flush()
        elif name == "sup":
            self.buf.append(self.script(el, _SUP, "^"))
        elif name == "sub":
            self.buf.append(self.script(el, _SUB, "_"))
        elif name in ("s", "del", "strike"):
            t = _inline_text(el)
            self.buf.append(f"~~{t}~~" if t.strip() else "")
        elif name == "q":
            self.buf.append(f"“{_inline_text(el)}”")
        elif name == "img":
            alt = (el.get("alt") or "").strip()
            self.buf.append(alt if len(alt) <= 6 else "")
        else:  # span、b、i、code、small、未知标签……：只要里面的字；里面有块级元素也照样分段
            self.walk(el)

    @staticmethod
    def script(el, table, mark):
        return script_text(_inline_text(el), table, mark)

    def list_block(self, el):
        ordered = el.name == "ol"
        try:
            n = int(el.get("start", 1))
        except ValueError:
            n = 1
        items = []
        for c in el.children:
            if isinstance(c, Tag) and c.name == "li":
                body = _render_children(c, sep="\n")
                marker = f"{n}. " if ordered else "- "
                n += 1
                if not body:
                    continue
                items.append(marker + _indent(body, " " * len(marker), first=False))
            elif isinstance(c, Tag) or (is_text(c) and c.strip()):  # 列表里直接放的别的东西，当一项
                body = _render_children(c, sep="\n") if isinstance(c, Tag) else c.strip()
                if body:
                    items.append(body)
        return "\n".join(items)

    def dl(self, el):
        has_dt = el.find("dt", recursive=False) is not None
        lines = []
        for c in el.children:
            if not isinstance(c, Tag):
                continue
            body = _render_children(c, sep="\n")
            if not body:
                continue
            if c.name == "dt":
                if lines:
                    self.blocks.append("\n".join(lines))
                lines = [body]
            elif c.name == "dd" and has_dt:
                lines.append(_indent(body, "  "))
            else:  # 只有 dd 的 dl 是 wiki 的“: 缩进”，当普通段落
                self.blocks.append(body)
        if lines:
            self.blocks.append("\n".join(lines))


def _indent(text, pad, first=True):
    lines = text.split("\n")
    return "\n".join((pad if (i or first) and ln else "") + ln for i, ln in enumerate(lines))


def _inline_text(el):
    w = _Writer()
    w.walk(el)
    w.flush()
    return " ".join(w.blocks).replace("\n", " ")


def _render_children(el, sep="\n\n"):
    w = _Writer()
    w.walk(el)
    w.flush()
    return sep.join(w.blocks)


def to_text(nodes):
    """一组节点（或一个节点）→ 纯文本，段落之间空一行"""
    if isinstance(nodes, (Tag, NavigableString)):
        nodes = [nodes]
    w = _Writer()
    for n in nodes:
        if is_text(n):
            w.buf.append(str(n))
        elif isinstance(n, Tag):
            w.element(n)
    w.flush()
    return postprocess("\n\n".join(w.blocks))


def html_to_text(html, keep_links=False, lang="zh"):
    soup = clean(BeautifulSoup(html, "html.parser"), keep_links, lang)
    root = soup.select_one(".mw-parser-output") or soup
    return to_text(list(root.children))


# ---------- 收尾 ----------
def postprocess(txt):
    txt = txt.replace(" ", " ").replace("​", "")
    # “6 （♥ ♥ ♥）”“11（ × 5.5）”这种图标换算只留前面的数字
    txt = re.sub(r"\s*（[\s♥×.\d]*）", lambda m: "" if re.search("[♥×]", m.group()) else m.group(), txt)
    txt = re.sub(r"(?:❤️|❤|💔|🖤|♥|🛡️?)+(?:\s*×\s*[\d.]+)?", "", txt)  # 英文 wiki 的心形/盔甲 emoji
    txt = re.sub(r"\[\[\|?\]\]|（\s*）|\(\s*\)", "", txt)
    txt = re.sub(r"^[ \t]*-[ \t]*$\n?", "", txt, flags=re.M)  # 图库删掉后剩下的空列表项
    txt = re.sub(r"[ \t]+$", "", txt, flags=re.M)
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
    # 页面给电脑版和手机版各放一份的提示框，会连着出现两次
    out = []
    for p in txt.split("\n\n"):
        if out and p.strip() and p.strip() == out[-1].strip() and len(p.strip()) > 8:
            continue
        out.append(p)
    txt = "\n\n".join(out)
    # 两段一组的重复（标题段 + 内容段）
    txt = re.sub(r"(\n\n|^)((?:[^\n]+\n\n[^\n]+))\n\n\2(?=\n\n|$)", r"\1\2", txt)
    return txt
