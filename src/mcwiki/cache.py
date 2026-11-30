"""磁盘缓存：gzip 压缩的 JSON。先写临时文件再改名，打断也不会留下半个文件；读坏了当作没缓存。"""
import gzip
import hashlib
import json
import os
import time

from . import config


def key(*parts):
    return hashlib.sha1("\x00".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def path(kind, lang, k):
    return os.path.join(config.cache_dir(), kind, lang, k + ".json.gz")


def read(p, ttl=None):
    """返回 (数据, 已过期?)；没有或读不出来返回 (None, False)。ttl=None 表示不管新旧"""
    try:
        age = time.time() - os.path.getmtime(p)
        with gzip.open(p, "rt", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError, EOFError):
        return None, False
    return data, (ttl is not None and age >= ttl)


def write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        # 缓存写不进去（只读目录、磁盘满）不影响这次查询


def age_days(p):
    try:
        return (time.time() - os.path.getmtime(p)) / 86400
    except OSError:
        return None


def size():
    """缓存总大小（字节）和文件数"""
    total = n = 0
    for root, _, files in os.walk(config.cache_dir()):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
                n += 1
            except OSError:
                pass
    return total, n
