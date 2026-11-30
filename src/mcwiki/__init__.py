"""mcwiki：在终端里查 Minecraft Wiki（中文 zh.minecraft.wiki / 英文 minecraft.wiki），按章节取纯文本。

命令行入口在 mcwiki.cli；也可以当库用：

    from mcwiki import load_page, split_sections, render
    lang, page = load_page("zh", "猪灵")
    secs = split_sections(page["html"], lang=lang)
    print(render(secs[:1]))
"""
__version__ = "1.0.0"

# 会写进 User-Agent，wiki 管理员看到异常流量时能找到项目
PROJECT_URL = "https://github.com/zcy0602/mcwiki-cli"

from .errors import McwikiError, NetworkError, PageNotFound, WikiAPIError  # noqa: E402
from .pages import load_page  # noqa: E402
from .sections import pick, render, split_sections  # noqa: E402

__all__ = ["__version__", "McwikiError", "NetworkError", "PageNotFound", "WikiAPIError",
           "load_page", "split_sections", "pick", "render"]
