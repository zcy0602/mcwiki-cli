"""把页面按标题切成章节，按编号/标题找章节，整页 grep，输出截断。"""
import re

from bs4 import BeautifulSoup, Tag

from .text import clean, is_text, to_text


def split_sections(html, keep_links=False, lang="zh"):
    """返回 [{num, level, title, anchor, nodes, size}]。num 像 3.1.2，导语的 num 是 "0"；size 是字数（含下级小节）"""
    soup = clean(BeautifulSoup(html, "html.parser"), keep_links, lang)
    root = soup.select_one(".mw-parser-output") or soup
    secs, counters = [], [0] * 7
    cur = {"num": "0", "level": 1, "title": "导语" if lang == "zh" else "Introduction", "anchor": "", "nodes": [], "own": 0}
    for node in list(root.children):
        h = None
        if isinstance(node, Tag):
            if node.name == "div" and "mw-heading" in (node.get("class") or []):
                h = node.find(re.compile(r"^h[2-6]$"))
            elif re.fullmatch(r"h[2-6]", node.name):
                h = node
        if h is not None:
            secs.append(cur)
            lvl = int(h.name[1]) - 1  # h2 → 1 级
            counters[lvl] += 1
            for i in range(lvl + 1, 7):
                counters[i] = 0
            num = ".".join(str(c) for c in counters[1:lvl + 1])
            cur = {"num": num, "level": lvl, "title": h.get_text(" ", strip=True), "anchor": h.get("id", ""),
                   "nodes": [], "own": 0}
        elif isinstance(node, Tag):
            cur["nodes"].append(node)
            cur["own"] += len(node.get_text(strip=True))
        elif is_text(node):
            cur["nodes"].append(node)
            cur["own"] += len(node.strip())
    secs.append(cur)
    for i, s in enumerate(secs):
        size = s["own"]
        if s["num"] != "0":
            for t in secs[i + 1:]:
                if t["level"] <= s["level"]:
                    break
                size += t["own"]
        s["size"] = size
    return secs


def subtree(secs, idx):
    """这一节和它的下级小节"""
    block = [secs[idx]]
    if secs[idx]["num"] == "0":
        return block
    for s in secs[idx + 1:]:
        if s["level"] <= secs[idx]["level"]:
            break
        block.append(s)
    return block


def find_section(secs, wanted):
    """按编号、锚点、完整标题、“父/子”路径、部分标题找。返回候选下标列表（可能为空）"""
    w = wanted.strip()
    cands = [i for i, s in enumerate(secs) if s["num"] == w or (s["anchor"] and s["anchor"] == w.replace(" ", "_"))]
    if not cands:
        cands = [i for i, s in enumerate(secs) if s["title"] == w]
    if not cands:
        cands = [i for i, s in enumerate(secs) if s["title"].lower() == w.lower()]
    if not cands and "/" in w:
        parent, child = [x.strip().lower() for x in w.rsplit("/", 1)]
        for i, s in enumerate(secs):
            if s["title"].lower() == child or child in s["title"].lower():
                for p in reversed(secs[:i]):  # 往前找最近的上级
                    if p["level"] < s["level"]:
                        if parent in p["title"].lower():
                            cands.append(i)
                        break
    if not cands:
        cands = [i for i, s in enumerate(secs) if s["num"] != "0" and w.lower() in s["title"].lower()]
    return cands


def pick(secs, wanted):
    """返回 (章节块列表, 提示列表)。提示是给人看的（哪一节没找到、有几处同名）"""
    blocks, notes = [], []
    for w in wanted:
        cands = find_section(secs, w)
        if not cands:
            notes.append(f"没有“{w.strip()}”这一节，用 --toc 看目录")
            continue
        if len(cands) > 1:
            others = "、".join(f"{secs[i]['num']} {secs[i]['title']}" for i in cands[1:6])
            notes.append(f"“{w.strip()}”有 {len(cands)} 处，取了 {secs[cands[0]]['num']}；其他：{others}")
        blocks.append(subtree(secs, cands[0]))
    return blocks, notes


def section_text(s):
    if "text" not in s:
        s["text"] = to_text(s["nodes"])
    return s["text"]


def render(block):
    parts = []
    for s in block:
        body = section_text(s)
        head = f"{'#' * (s['level'] + 1)} {s['num']} {s['title']}" if s["num"] != "0" else ""
        parts.append((head + "\n" + body).strip() if body else head)
    return "\n\n".join(p for p in parts if p)


def toc(secs):
    return "\n".join(f"{'  ' * (s['level'] - 1)}{s['num']} {s['title']}  ({kfmt(s['size'])})"
                     for s in secs if s["num"] != "0")


def kfmt(n):
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def grep(secs, pattern, context=1):
    """整页找（正则，不分大小写；不是合法正则就按字面找），标出在哪一节"""
    try:
        rx = re.compile(pattern, re.I)
    except re.error:
        rx = re.compile(re.escape(pattern), re.I)
    out, hits = [], 0
    for s in secs:
        lines = section_text(s).splitlines()
        idx = [i for i, ln in enumerate(lines) if rx.search(ln)]
        if rx.search(s["title"]) and not idx:
            out.append(f"§{s['num']} {s['title']}  （标题匹配）")
        if not idx:
            continue
        hits += len(idx)
        out.append(f"§{s['num']} {s['title']}")
        shown = set()
        for i in idx:
            for j in range(max(0, i - context), min(len(lines), i + context + 1)):
                if j not in shown and lines[j].strip():
                    shown.add(j)
                    out.append(("> " if j == i else "  ") + lines[j])
        out.append("")
    if not out:
        return f"整页没有匹配“{pattern}”的内容。"
    return f"匹配 {hits} 行：\n" + "\n".join(out).rstrip()


def truncate(text, limit):
    """超过 limit 字就在换行处截断，返回 (文本, 被截掉的字数)。limit=0 不截断"""
    if not limit or len(text) <= limit:
        return text, 0
    cut = text.rfind("\n", 0, limit)
    cut = cut if cut > limit * 0.6 else limit
    return text[:cut], len(text) - cut
