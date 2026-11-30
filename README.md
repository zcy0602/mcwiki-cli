# mcwiki-cli

在终端里查 [Minecraft Wiki](https://zh.minecraft.wiki/) 的小工具。可以自己用，也可以交给你的 AI 助手（Claude Code、Codex、Cursor……）用。

```bash
mcwiki 猪灵 -s 以物易物      # 只要“以物易物”这一节，纯文本
mcwiki --recipe 金头盔        # 合成配方
mcwiki --drops 烈焰棒         # 哪些生物掉它
```

## 为什么要做这个

- **wiki 页面太长**：一页动辄十几万字，AI 用网页抓取工具读的时候，往往只能逐字读到前面一截，后面就只剩摘要了。mcwiki 先给目录（每节有多少字），再按节去取，要多少取多少。
- **表格和合成格读得懂**：信息框、数据表都压成 `| 格 | 格 |` 一行一行的形式；合成格写成 `〔合成：aaa/abb/bb·（a=下界合金碎片，b=金锭） ⇒ 下界合金锭〕`（形状 + 图例），熔炉、锻造台、酿造台也一样处理。公式写成 `min{2(h − 1), 40}` 这样的一行。
- **合成、掉落、交易直接查数据库**：用的是 wiki 自己的结构化数据（Bucket），比在页面上找表格准。
- **中英文都能查**：默认查中文 wiki（简体）；中文页名加 `--en` 会自动跳到对应的英文页（英文 wiki 往往更全）。
- **断网也能用**：页面缓存 7 天；连不上 wiki 时先用旧缓存，再不行用离线包（Kiwix `.zim`）。

## 安装

需要 Python 3.9 或更新的版本。推荐用 [pipx](https://pipx.pypa.io/) 或 [uv](https://docs.astral.sh/uv/) 安装（会自动放进 PATH）：

```bash
pipx install "git+https://github.com/zcy0602/mcwiki-cli"
```

```bash
uv tool install "git+https://github.com/zcy0602/mcwiki-cli"
```

要用离线包的话，装的时候带上 `[offline]`：

```bash
pipx install "mcwiki-cli[offline] @ git+https://github.com/zcy0602/mcwiki-cli"
```

装好以后先跑这两条：

```bash
mcwiki --setup
```

```bash
mcwiki --doctor
```

`--setup` 会下载游戏名字表（`zh_CN.lang` + `en_US.lang`，约 1.6 MB），用来做中英文物品名互查。如果 GitHub 连不上，它会自动改用 jsDelivr 镜像。还是下载不了的话，也可以从基岩版服务器或者游戏目录里拷：`mcwiki --setup <BDS 目录>`。不装名字表也能用，只是用中文名查配方、离线时把中文页名转成英文页名，会差一些。

`--doctor` 会检查数据目录、名字表、离线包和网络。

## 用法

| 命令 | 作用 |
|---|---|
| `mcwiki 猪灵` | 导语 + 信息框 + 目录（每节带字数）。**先看目录，再决定取哪一节** |
| `mcwiki 猪灵 --toc` | 只看目录 |
| `mcwiki 猪灵 -s 敌对状态的程度` | 取一节（包括下面的小节），可以写多次。写法：完整标题、部分标题、目录编号 `3.1.2`、`父节/子节`（如 `历史/基岩版`），或者直接写成 `猪灵#以物易物` |
| `mcwiki 猪灵 --grep '金块\|金锭' -C 1` | 整页里搜（正则，不分大小写），会标出在哪一节。不知道在哪节的时候先用这个 |
| `mcwiki 猪灵 --all` | 全文（默认最多 15000 字，`--max 0` 不截断） |
| `mcwiki 猪灵 --en -s Aggravation` | 中文页名 + `--en`：跳到英文页 |
| `mcwiki Bartering --zh` | 英文页名 + `--zh`：跳到中文页 |
| `mcwiki Golden Helmet --en` | 页名里有空格，可以不加引号 |
| `mcwiki --search 灵魂疾行` | 全文搜索，列出页名和片段 |
| `mcwiki --recipe 金头盔` | 合成配方（3×3 网格，物品名中英文都行） |
| `mcwiki --drops 烈焰棒 [--java]` | 哪些生物掉它（默认基岩版数据，抢夺 0/I/II/III 的概率） |
| `mcwiki --trade 附魔书` | 村民/流浪商人：谁卖它、谁收它，价格、基岩版出现概率 |
| `--links` | 保留链接目标，写成 `〔页名〕` |
| `--refresh` | 不用缓存 |
| `--offline` | 只用离线包 |

页面不存在时，会列出几个相近的页名；碰到重定向会注明（例如 金头盔 → 盔甲）。

退出码：`0` 成功，`1` 查不到或出错（原因写在 stderr），`2` 参数不对。

### 输出长什么样

```text
$ mcwiki --recipe 金头盔
合成「金头盔」（Golden Helmet）
- 【盔甲】×1
    | 金锭 | 金锭 | 金锭 |
    | 金锭 | · | 金锭 |
```

读的时候注意这几点：

- 第一行是页名、链接和版本号（`rev …，取于 …`）。如果显示的是离线包或者旧缓存，这一行会写明。
- 表格：合并单元格已经展开；多层表头合成一行（`堆叠数·3×`）；只有一个值的表头行和表格标题写成 `【标题】`；单元格里的换行写成 `；`。
- 勾叉格是 `✓ ✗ ~`；上标写成 `3²`、`10⁶`；`[仅Java版]` / `[仅基岩版]` 这类标记原样保留。
- 游戏界面：`〔合成：形状（图例） ⇒ 产物〕`（`·` 表示空格子），`〔熔炉：原料 + 燃料 … ⇒ 产物〕`，`〔锻造台：…〕`，`〔酿造台：放入的药水 + 材料〕`，`〔物品：A、B…〕`，`〔视频：youtube ID〕`。轮播的备选物品用 `/` 连起来。
- 同一节里常常有 Java 版、基岩版两张表，看清楚是哪一版。

## 给 AI 用

[`skills/mcwiki/SKILL.md`](skills/mcwiki/SKILL.md) 是写给 AI 看的使用说明：什么时候该查、先看目录再取节、怎么读输出、出错了怎么办。

- **Claude Code**：把 `skills/mcwiki/` 整个文件夹拷到 `~/.claude/skills/`（所有项目都能用）或者项目里的 `.claude/skills/`。之后问 MC 相关的问题，它就会自己去调 `mcwiki`。
- **Codex / Cursor / 其他**：把 SKILL.md 的正文贴进项目的 `AGENTS.md`、规则文件或者系统提示词里。

最重要的一条：让 AI **用 mcwiki 查，不要用网页抓取去读 wiki 页面**。

## 离线包

离线包是 [Kiwix](https://kiwix.org/) 格式的整站快照：

1. 在 [library.kiwix.org](https://library.kiwix.org/#lang=&q=minecraft) 搜 `minecraft`。英文全站包是 `minecraft.wiki_en_all_full_<年-月>.zim`，约 2.2 GB；中文也有包。下载地址是 `https://download.kiwix.org/zim/other/<文件名>`，在后面加上 `.sha256` 就是对应的校验值。
2. 放进数据目录下的 `zim/` 文件夹（具体路径 `mcwiki --doctor` 会显示），或者用环境变量 `MCWIKI_ZIM_DIR` / 参数 `--zim` 指定。
3. 装上 `libzim`：`pip install libzim`，或者安装 mcwiki 时带 `[offline]`。

离线能用的：页面、目录、`-s`、`--grep`、`--search`。`--recipe/--drops/--trade` 是 wiki 的在线数据库，离线不行（不过查过的有 7 天缓存）。离线包只有英文版的话，中文页名会靠名字表转成英文页名（猪灵 → Piglin）。离线内容可能比在线的旧，能联网时以在线为准。

## 数据放在哪

| | 默认位置 | 环境变量 |
|---|---|---|
| 总目录 | Windows `%LOCALAPPDATA%\mcwiki`，macOS `~/Library/Application Support/mcwiki`，Linux `~/.local/share/mcwiki` | `MCWIKI_HOME` |
| 缓存（可以随便删） | `<总目录>/cache` | `MCWIKI_CACHE_DIR` |
| 名字表 | `<总目录>/names` | |
| 离线包 | `<总目录>/zim` | `MCWIKI_ZIM_DIR`（多个用 `:` 隔开，Windows 用 `;`） |

其他环境变量：`MCWIKI_USER_AGENT` 用来自定义 User-Agent；`MCWIKI_NO_NETWORK=1` 当作断网（测试用）。

## 请友好地使用

wiki 是志愿者维护的。mcwiki 会缓存页面、遇到 429/5xx 会退避重试、请求里带 `maxlag`，并且用固定的 User-Agent 表明身份。**请不要拿它批量爬整个站**，要整站内容的话请用离线包。

## 版权和许可

- 代码：[MIT](LICENSE)。
- wiki 内容：[zh.minecraft.wiki](https://zh.minecraft.wiki/) 和 [minecraft.wiki](https://minecraft.wiki/) 的内容都以 [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/) 授权，版权归各自的编者。mcwiki 只是在你的电脑上读取和转换，项目本身不包含 wiki 内容。转载输出时请注明来源（输出第一行就是链接），并遵守这份协议（署名、非商业、相同方式共享）。
- 游戏名字表属于 Mojang。`--setup` 是从 Mojang 官方仓库 [Mojang/bedrock-samples](https://github.com/Mojang/bedrock-samples) 下载的，使用时受 [Minecraft EULA](https://www.minecraft.net/eula) 约束，不随本项目分发。
- 本项目是非官方的，与 Mojang、Microsoft、Minecraft Wiki 都没有关系。

## 开发

```bash
pip install -e ".[offline]"
```

```bash
python -m unittest discover -s tests
```

```bash
python tests/live_regression.py
```

第一条装成可编辑模式；第二条是单元测试，不联网，几秒钟就跑完；第三条是联网的回归测试，会对真实的 wiki 跑一遍。代码结构和实现要点见 [AGENTS.md](AGENTS.md)。

---

### English

`mcwiki` is a command-line reader for the Minecraft Wiki (Chinese `zh.minecraft.wiki` by default, English `minecraft.wiki` with `--en`). It returns compact plain text by section, made for humans and LLM agents: tables become `| cell | cell |` rows, crafting grids become one-line shape + legend, and MathML formulas become linear text. It also queries the wiki's structured data for recipes (`--recipe`), mob drops (`--drops`) and villager trades (`--trade`). Pages are cached for 7 days, and when the network is down it falls back to stale cache and then to a Kiwix `.zim` offline dump.

Install with `pipx install "git+https://github.com/zcy0602/mcwiki-cli"`, run `mcwiki --setup` once (downloads Mojang's official name tables for Chinese ↔ English item names), then `mcwiki --help`. Agent instructions are in [`skills/mcwiki/SKILL.md`](skills/mcwiki/SKILL.md). Wiki content is CC BY-NC-SA 3.0 and belongs to its contributors. This project is not affiliated with Mojang, Microsoft or the Minecraft Wiki.
