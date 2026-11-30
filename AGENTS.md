# 开发说明（给改代码的人和 AI）

用户可见的文字（输出、报错、提示）都是简体中文；代码注释也是中文。改输出格式前先想想 AI 读起来是不是更省事、更不容易误解。

## 结构

```
src/mcwiki/
  cli.py       命令行：参数、各个命令、输出和截断、--doctor
  pages.py     取页面：在线（带缓存）→ 过期缓存 → 离线包；语言链接、搜索、候选页名
  net.py       api.php 请求：重试/退避（429、5xx、maxlag）、gzip、User-Agent、页面链接
  cache.py     gzip JSON 缓存，原子写入，读坏了当没缓存
  text.py      HTML → 纯文本：clean()（删东西、表格压行、游戏界面控件、公式）+ 自己的块级排版器
  sections.py  按标题切章节、找章节、grep、目录、截断
  data.py      Bucket 数据：合成、掉落、交易；备注交给 wiki 渲染
  names.py     中英文名对照（游戏名字表 + EXTRA_TITLES）
  offline.py   Kiwix .zim（libzim 3.x / 4.x 都支持）
  assets.py    --setup：下载/拷贝名字表
  config.py    数据目录和环境变量
  errors.py    McwikiError 及子类（“正常的失败”，命令行打印后退出码 1）
tests/
  test_*.py            单元测试，不联网（unittest；fixtures/page_zh.html 是自己编的页面）
  live_regression.py   联网回归测试，对真实 wiki 跑命令行
skills/mcwiki/SKILL.md 给用户的 AI 看的使用说明
```

## 测试

```bash
python -m unittest discover -s tests          # 必跑，秒级
python tests/live_regression.py               # 改了解析/排版就跑；--fresh 不用缓存；可以加关键词只跑一部分
```

修一个解析问题 = 加一条 live_regression 用例（说明里写清楚修的是什么）+ 能抽象出来的话在 fixtures 里加一段 HTML 做单元测试。fixtures 里不要放 wiki 原文（CC BY-NC-SA），自己编内容、照抄结构。

兼容：Python 3.9+（不要用 `match`、`X | Y` 类型注解、`zip(strict=)` 之类）；运行时依赖只有 beautifulsoup4，libzim 是可选的。

## 实现要点

- **取页面**：`action=parse&prop=text|revid|langlinks&redirects=1&disableeditsection=1&disablelimitreport=1`，中文加 `variant=zh-cn`。一次请求拿到渲染后的 HTML，模板都展开了；不要走 wikitext + expandtemplates（慢几十倍、模板渲染不全）。
- **删掉的东西**（`text.DROP`）：导航框、脚注、`.noprint`、图标、图片框 `<figure>`（只剩“××的界面”这种说明）、英文页给计算器用的 JSON（`pre.history-json` / `pre.chestcontents-json`）、`.mcw-calc`（“正在加载互动小工具”）、`.mobileonly`（手机版重复的提示框）、`.searchaux[style*=display:none]`。**`.searchaux` 本身不能整个删**：提示框、“主条目/参见”都带这个 class。
- **顺序很重要**：视频 → 游戏界面控件（物品名在图标的 title 上，要在删图标之前做）→ DROP → 勾叉格 → 图标 → 链接 → 公式 → 表格（里层先处理）。
- **表格**（`flatten_table`）：合并单元格展开；表头的 colspan 复制到每列，数据格的 colspan 只放第一列，rowspan 往下复制；开头连续的全 th 行里只有一个值的当标题，其余合成列名；全空列删掉；表头相同、内容相同或为空的相邻列（图标列 + 名字列）合并，纯数字列不合并；`<caption>` 写成【】。单元格里块级元素/换行用“；”，上下标走 `script_text`（质因数 2² 不能变成 22）。
- **排版**：以前用 pandoc，现在是 `text._Writer`（纯 Python）。和 pandoc 在 496 个页面、6466 个章节上比对过（目录完全一致，内容差异只有表格标题、公式、`^([仅Java版])` 这类刻意的改进）。不要再引入 pandoc：它会联网下载 `<iframe>`，而且多一个外部依赖。
- **公式**：minecraft.wiki 输出 MathJax 生成的纯 MathML（没有 TeX 注释），`_mml` 把它线性化：`mfrac` → `a/b`，`msup` → `x²` 或 `x^(…)`，`mtable` → 行用“; ”、格用“, ”。花体数学字母靠 NFKC 还原，U+2061 这类不可见运算符删掉。有 `annotation[encoding=application/x-tex]` 时优先用 TeX。
- **Bucket**：`action=bucket&query=bucket("crafting_recipe").select(...).where("output","Golden Helmet").limit(200).run()`；表有 crafting_recipe、droptable、trade、spawn_table、advancement 等。两边 wiki 的物品名都是英文。备注是 wikitext，合起来 POST 给 `action=parse` 渲染一次（中文加 variant，繁转简、去掉 `-{}-`）。
- **名字**：游戏名字表同一个键对应中英文（`item.*.name` / `tile.*.name` 给物品；页名再加 `entity.*`、`enchantment.*`、`effect.*`、`potion.*`）；结构/维度/机制页不在名字表里，写在 `names.EXTRA_TITLES`。查不到再用中文 wiki 页面的英文语言链接。
- **缓存**：`<cache>/pages|langlinks|bucket|notes/<lang>/<sha1前16位>.json.gz`；页面和 Bucket 7 天，语言链接和备注 30 天。连不上网时过期缓存照用（页面头部会写“这是 N 天前的缓存”）。
- **离线包**：mwoffliner 抓的 HTML 和在线 API 结构一样（`.mw-parser-output` + `mw-heading`），清理/分节代码通用；链接是相对路径（`_link_target` 处理）。libzim 4.x 是 snake_case、搜索结果带标题和片段；3.x 是 camelCase、只给路径（`offline._call` 兼容）。libzim 4 要 Python 3.11+。
- **礼貌**：固定 User-Agent（带仓库地址 `PROJECT_URL`）、`maxlag=5`、429 看 Retry-After。

## 发布

改 `src/mcwiki/__init__.py` 的 `__version__`，在 CHANGELOG.md 写一段，跑两套测试。
