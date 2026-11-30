"""MediaWiki API 请求：重试、退避、gzip。"""
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from . import PROJECT_URL, __version__, config
from .errors import NetworkError, PageNotFound, WikiAPIError

SITES = {"zh": "https://zh.minecraft.wiki/api.php", "en": "https://minecraft.wiki/api.php"}
BASE = {"zh": "https://zh.minecraft.wiki/w/", "en": "https://minecraft.wiki/w/"}
ZH_VARIANT = "zh-cn"   # 中文 wiki 输出简体
TIMEOUT = 30
RETRIES = 3            # 429/5xx/网络错误最多再试几次


def user_agent():
    ua = os.environ.get("MCWIKI_USER_AGENT", "").strip()
    if ua:
        return ua
    contact = f"+{PROJECT_URL}; " if PROJECT_URL else ""
    return f"mcwiki-cli/{__version__} ({contact}read-only command-line reader)"


def page_url(lang, title):
    """页面链接：空格换成 _，ASCII 里的特殊字符转义，中文原样保留（短、复制也能打开）"""
    t = title.replace(" ", "_")
    return BASE[lang] + "".join(c if ord(c) > 127 else urllib.parse.quote(c, safe="/:()_,'!-.~*") for c in t)


def _read_json(resp):
    raw = resp.read()
    if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def request(url, data=None, timeout=TIMEOUT):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"})
    return urllib.request.urlopen(req, timeout=timeout)


def api(lang, _post=False, _retries=RETRIES, _timeout=TIMEOUT, **params):
    """调一次 api.php，返回 JSON。页面不存在 → PageNotFound；连不上 → NetworkError；其他错误 → WikiAPIError"""
    if config.no_network():
        raise NetworkError(f"连不上 {SITES[lang]}：MCWIKI_NO_NETWORK 已设置")
    params = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
    body = urllib.parse.urlencode(params)
    url = SITES[lang] + ("" if _post else "?" + body)
    data = body.encode("utf-8") if _post else None
    for attempt in range(_retries + 1):
        last = attempt == _retries
        try:
            with request(url, data, _timeout) as r:
                d = _read_json(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and not last:
                wait = (e.headers.get("Retry-After") or "").strip()
                time.sleep(min(int(wait) if wait.isdigit() else 3 * (attempt + 1), 30))
                continue
            if e.code >= 500 or e.code == 429:
                raise NetworkError(f"{SITES[lang]} 返回 HTTP {e.code}（重试 {_retries} 次后放弃）")
            raise WikiAPIError(f"{SITES[lang]} 返回 HTTP {e.code}")
        except (OSError, ValueError) as e:  # URLError、超时、连接被重置、返回的不是 JSON
            if last:
                raise NetworkError(f"连不上 {SITES[lang]}：{getattr(e, 'reason', e)}")
            time.sleep(1.5 * (attempt + 1))
            continue
        err = d.get("error") if isinstance(d, dict) else None
        if err:
            code = err.get("code")
            if code == "maxlag" and not last:  # 服务器忙，按它说的等一下
                time.sleep(min(float(err.get("lag", 5)), 10))
                continue
            if code in ("missingtitle", "invalidtitle"):
                raise PageNotFound(params.get("page", ""), lang)
            raise WikiAPIError(f"wiki 返回错误：{err.get('info', err)}")
        return d
    raise NetworkError(f"连不上 {SITES[lang]}")
