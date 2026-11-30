"""给用户看的错误。命令行把 message 打到 stderr、退出码 1；当库用时照常 except。"""


class McwikiError(Exception):
    """所有“正常的失败”（查不到、连不上、参数不对）的基类，不是程序 bug"""


class NetworkError(McwikiError):
    """连不上 wiki（已经重试过）"""


class WikiAPIError(McwikiError):
    """wiki 的 API 返回了错误"""


class PageNotFound(McwikiError):
    def __init__(self, title, lang, offline=False):
        self.title, self.lang, self.offline = title, lang, offline
        super().__init__(f"没有「{title}」这个页面")
