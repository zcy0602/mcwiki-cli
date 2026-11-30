"""数据放在哪：缓存、游戏名字表、离线包。全部可以用环境变量改。

  MCWIKI_HOME        总目录（默认：Windows %LOCALAPPDATA%\\mcwiki，macOS ~/Library/Application Support/mcwiki，
                     Linux $XDG_DATA_HOME/mcwiki 或 ~/.local/share/mcwiki）
  MCWIKI_CACHE_DIR   缓存目录（默认 <HOME>/cache）
  MCWIKI_ZIM_DIR     离线包所在目录或文件，多个用路径分隔符（: 或 Windows 的 ;）隔开；<HOME>/zim 总会找
  MCWIKI_USER_AGENT  自定义 User-Agent
  MCWIKI_NO_NETWORK  设成 1 就当作断网（测试离线回退用）
"""
import os
import sys

APP = "mcwiki"
PAGE_TTL = 7 * 86400      # 页面、Bucket 查询
NOTES_TTL = 30 * 86400    # 渲染过的备注、语言链接


def _env_path(name):
    v = os.environ.get(name, "").strip()
    return os.path.abspath(os.path.expanduser(v)) if v else ""


def home():
    p = _env_path("MCWIKI_HOME")
    if p:
        return p
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, APP)


def cache_dir():
    return _env_path("MCWIKI_CACHE_DIR") or os.path.join(home(), "cache")


def names_dir():
    return os.path.join(home(), "names")


def zim_paths(extra=()):
    """要找离线包的地方（目录或 .zim 文件），按优先级排"""
    out = list(extra)
    env = os.environ.get("MCWIKI_ZIM_DIR", "")
    out += [os.path.abspath(os.path.expanduser(p)) for p in env.split(os.pathsep) if p.strip()]
    out.append(os.path.join(home(), "zim"))
    return list(dict.fromkeys(out))


def no_network():
    return os.environ.get("MCWIKI_NO_NETWORK", "").strip() not in ("", "0")
