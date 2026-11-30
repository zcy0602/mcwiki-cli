"""mcwiki --setup：准备游戏名字表（zh_CN.lang、en_US.lang）。

这两个文件是 Mojang 的，项目里不带。默认从 Mojang 官方仓库 Mojang/bedrock-samples 下载（GitHub 连不上时
改用 jsDelivr 镜像同一个仓库），也可以从本机的基岩版服务器（BDS）或游戏目录里拷：
  mcwiki --setup                         # 下载
  mcwiki --setup /path/to/bedrock-server # 在这个目录里找 resource_packs/vanilla/texts/
"""
import gzip
import json
import os
import shutil
import time

from . import config, net
from .errors import McwikiError
from .names import LANG_FILES, load_lang

REPO = "Mojang/bedrock-samples"
SOURCES = [
    f"https://raw.githubusercontent.com/{REPO}/main/resource_pack/texts/{{file}}",
    f"https://cdn.jsdelivr.net/gh/{REPO}@main/resource_pack/texts/{{file}}",
]
EULA = "https://www.minecraft.net/eula"
MIN_ITEMS = 500   # 少于这么多 item./tile. 名字就不是正经的名字表


def _count_items(path):
    d = load_lang(path)
    return sum(1 for k in d if k.startswith(("item.", "tile.")) and k.endswith(".name"))


def _install(files, source, log):
    """files: {文件名: 本地临时路径}。检查后放进名字表目录"""
    dst = config.names_dir()
    os.makedirs(dst, exist_ok=True)
    counts = {}
    for name, src in files.items():
        try:
            counts[name] = _count_items(src)
        except (OSError, UnicodeDecodeError) as e:
            raise McwikiError(f"{name} 读不出来：{e}")
        if counts[name] < MIN_ITEMS:
            raise McwikiError(f"{name} 里只有 {counts[name]} 个物品名，不像游戏的名字表（{src}）")
    for name, src in files.items():
        tmp = os.path.join(dst, name + ".tmp")
        with open(src, "rb") as f, open(tmp, "wb") as g:
            g.write(f.read())
        os.replace(tmp, os.path.join(dst, name))
    info = {"source": source, "date": time.strftime("%Y-%m-%d %H:%M"), "items": counts}
    with open(os.path.join(dst, "SOURCE.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    log(f"名字表已放进 {dst}（物品/方块名 {min(counts.values())} 个）")
    return dst


def download(log=print):
    log(f"从 Mojang 官方仓库 {REPO} 下载游戏名字表（{' + '.join(LANG_FILES)}，约 1.6 MB）。")
    log(f"这两个文件属于 Mojang，下载即表示同意 Minecraft 最终用户许可协议（EULA）：{EULA}")
    tmpdir = os.path.join(config.names_dir(), ".download")
    os.makedirs(tmpdir, exist_ok=True)
    try:
        return _download_into(tmpdir, log)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _download_into(tmpdir, log):
    errors = []
    for tmpl in SOURCES:
        host = tmpl.split("/")[2]
        got = {}
        try:
            for name in LANG_FILES:
                with net.request(tmpl.format(file=name), timeout=60) as r:
                    data = r.read()
                    if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                        data = gzip.decompress(data)
                p = os.path.join(tmpdir, name)
                with open(p, "wb") as f:
                    f.write(data)
                got[name] = p
            log(f"  {host} ✓")
            return _install(got, tmpl.format(file="*.lang"), log)
        except (OSError, ValueError) as e:  # 连不上、超时、HTTP 错误
            errors.append(f"{host}：{getattr(e, 'reason', e)}")
            log(f"  {host} ✗ {getattr(e, 'reason', e)}")
        except McwikiError as e:
            errors.append(f"{host}：{e}")
            log(f"  {host} ✗ {e}")
    raise McwikiError("名字表下载失败：" + "；".join(errors) +
                      "\n也可以从基岩版服务器或游戏目录里拷：mcwiki --setup <BDS 或游戏的目录>")


def find_texts_dir(root, max_depth=8):
    """在 root 下面找同时有 zh_CN.lang 和 en_US.lang 的目录，优先 vanilla 资源包里的"""
    root = os.path.abspath(os.path.expanduser(root))
    if os.path.isfile(root):
        root = os.path.dirname(root)
    if not os.path.isdir(root):
        raise McwikiError(f"没有这个目录：{root}")
    found = []
    base_depth = root.rstrip(os.sep).count(os.sep)
    for d, subdirs, files in os.walk(root):
        if d.count(os.sep) - base_depth >= max_depth:
            subdirs[:] = []
        subdirs[:] = [s for s in subdirs if not s.startswith(".") and s not in ("worlds", "node_modules")]
        lower = {f.lower(): f for f in files}
        if all(n.lower() in lower for n in LANG_FILES):
            found.append((d, {n: os.path.join(d, lower[n.lower()]) for n in LANG_FILES}))
    if not found:
        raise McwikiError(f"{root} 下面没找到 {' 和 '.join(LANG_FILES)}。基岩版服务器在 resource_packs/vanilla/texts/，"
                          f"Windows 版游戏在安装目录的 data/resource_packs/vanilla/texts/")

    def score(item):
        d, files = item
        return ("vanilla" in d.lower().split(os.sep), os.path.getsize(files["zh_CN.lang"]))
    return max(found, key=score)


def copy_from(path, log=print):
    d, files = find_texts_dir(path)
    log(f"从 {d} 拷贝名字表")
    return _install(files, d, log)


def info():
    """名字表的来源记录（--doctor 用）"""
    try:
        with open(os.path.join(config.names_dir(), "SOURCE.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
