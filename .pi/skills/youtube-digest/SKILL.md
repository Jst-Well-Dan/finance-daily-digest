---
name: youtube-digest
description: 一键完成解读君 YouTube 频道视频的增量下载、转写、结构化笔记与视频总结。用于用户要求"获取YouTube视频并总结""处理解读君视频""下载并转写解读君频道视频""视频日报""一键处理视频"时触发。只处理解读君视频，不涉及小鹅通/蹊涯尊享圈帖子和股票池；如需处理帖子，使用 `xiaoe-fetch-and-summarize` 技能。
---

# 解读君视频获取、转写与总结

## 目标

把"增量下载解读君新视频""转写为文字稿""生成结构化笔记"和"撰写视频总结"串成一个连续工作流，和帖子处理完全独立，可以单独触发、单独排期，不依赖帖子技能是否运行过。

## 依赖

执行前必须读取并遵守这两个本地 skill：

1. `.pi/skills/video-downloader/SKILL.md`
2. `.pi/skills/video-transcriber/SKILL.md`

`video-downloader` 使用 `yt-dlp` 下载频道视频并维护 `--download-archive` 去重；`video-transcriber` 把音轨转成 Markdown 文字稿。不要用脚本或关键词规则自动生成总结正文。

> **脚手架自检（本项目新增）**：若数据根下缺失 `content_paths.json` 或 `scripts/resolve_daily_dir.py`，须先创建（`content_paths.json` 含 `{"daily_dir":"daily"}`，`resolve_daily_dir.py` 支持 `--date YYYYMMDD --ensure` 输出 `<daily_dir>/YYYYMMDD`），再继续流程。禁止假设绝对路径。

## 输出路径配置

每日产出根目录由数据根（pi 会话工作目录，见下）的 `content_paths.json` 中 `daily_dir` 决定（当前值为 `daily`）。以下用 `<daily_dir>` 代称；下载命令应先运行 `python scripts/resolve_daily_dir.py --date YYYYMMDD --ensure` 获取实际目录。

## 默认路径

**路径约定（重要）**：pi 会话的工作目录就是数据根（先运行 `pwd` 确认；数据根下应有 `content_paths.json`、`.pi/skills/`、`scripts/`、`daily/`、`stock_pool.json`）。以下所有路径均为**相对数据根的相对路径**（如 `.pi/skills/...`、`scripts/resolve_daily_dir.py`），不要硬编码或假设绝对位置——开发模式与打包后 exe 的数据根位置不同，绝对路径会在他人机器或打包版上失效。

YouTube 频道：

`https://www.youtube.com/@JIEDU369/videos`

YouTube 下载归档（跨运行去重，按视频 ID）：

`.pi/skills/youtube-digest/.youtube_download_archive.txt`

视频转写脚本：

`.pi/skills/video-transcriber/scripts/transcribe_siliconflow.py`

频道下载编排脚本（必用；启用本机 Node.js 供 YouTube JS 提取，并将 `--break-on-reject` 到达日期下界时的**预期**非零退出码归一为成功；真实下载错误仍会原样失败。已彻底确认 yt-dlp 解析策略：常规方案优先探测 `PATH` 与 `Roaming/Python/.../Scripts/yt-dlp.exe`，若均不存在则一次性回退至 `python -m yt_dlp`，不再重复尝试失败的常规方案；格式已固定为 `bv*+ba/b` 以兼容 YouTube SABR 实验）：

`.pi/skills/youtube-digest/scripts/download_youtube_channel.py`

批量转写编排脚本（推荐，串起提取音频→转写→写元信息→清理，内置最多 3 路并发，并把进度写入 `--status-file` 供外部轮询）：

`.pi/skills/youtube-digest/scripts/process_video_transcripts.py`

> `scripts/orchestrate_transcribe.py` 是同一批处理逻辑的早期版本，功能上被 `process_video_transcripts.py` 覆盖（后者多了状态文件、更严格的产物校验）。暂保留未删除，新流程一律使用 `process_video_transcripts.py`，不要两个都调用。

默认输出目录：

`<daily_dir>/YYYYMMDD`（和帖子技能共享同一日期目录约定，视频各自落在独立子目录，不会冲突）

默认视频目录与转写稿：

`<daily_dir>/YYYYMMDD/视频标题 [视频ID]/视频标题 [视频ID].md`

默认视频结构化笔记：

`<daily_dir>/YYYYMMDD/视频标题 [视频ID]/视频标题 [视频ID]_结构化笔记.md`

默认视频清洗稿（模板加工的中间产物，原文不覆盖）：

`<daily_dir>/YYYYMMDD/视频标题 [视频ID]/视频标题 [视频ID]_清洗版.md`

默认视频总结文件：

`<daily_dir>/YYYYMMDD/YYYYMMDD_解读君视频总结.md`

## 模型与本地配置（.env）

所有可变参数（模型、频道、下载窗口、cookies、清洗开关）集中在仓库根 `.env`，模板见 `.env.example`，
说明见 `CONFIG.md`。脚本通过 `scripts/env_loader.py` 加载，**不覆盖**已存在的环境变量，
所以命令行显式赋值永远优先。

- `YOUTUBE_NOTES_MODEL` — 结构化笔记 + 一句话 TL;DR
- `YOUTUBE_CLEAN_MODEL` — 转写稿清洗的 LLM 层（留空则跟随上一条）
- `YOUTUBE_CHANNELS` — 要抓的频道 URL，空格/逗号分隔
- `SILICONFLOW_API_KEY` — 语音转写（必填）

**模型名必须带 provider 前缀**（如 `opendesign/deepseek-v4.1-flash`）。裸名在多个 provider
下同名时 pi 会直接报 `Model xxx is ambiguous across providers` 而失败。

## 增量范围策略

本技能不再和帖子技能共用日期范围（两者已解耦，可能各自独立排期）。默认用**滚动回溯窗口**代替"记录上次运行时间"的状态文件：

- 未指定范围时，`--dateafter` = 今天 - 14 天，`--datebefore` = 明天。
- 用户指定 `--start/--end` 或 `--days N` 时按用户范围执行。
- 依赖 `--download-archive` 按视频 ID 去重，14 天的窗口有重叠也不会重复下载或重复转写，代价是每次多扫描几天，可接受。
- 如果用户超过 14 天没有运行本技能，需要显式加大回溯天数，否则会漏掉更早的视频。

## 工作流

1. 读取两个依赖 skill 的 `SKILL.md`，确认 `yt-dlp`、Node.js、`ffmpeg` 和 `SILICONFLOW_API_KEY` 可用。若 `yt-dlp` 报告版本已超过 90 天，先用其所属 Python 环境执行 `python -m pip install --upgrade yt-dlp`；不要把版本警告当作下载成功。
2. 按增量范围策略计算 `--dateafter`/`--datebefore`，**必须**调用频道下载编排脚本增量下载解读君频道视频，而不是手写 `yt-dlp` 命令。例如：
   ```bash
   python .pi/skills/youtube-digest/scripts/download_youtube_channel.py \
     --run-dir "$(python scripts/resolve_daily_dir.py --date YYYYMMDD --ensure)" \
     --dateafter YYYYMMDD --datebefore YYYYMMDD \
     --archive .pi/skills/youtube-digest/.youtube_download_archive.txt \
     --yt-dlp "<yt-dlp 绝对路径>"
   ```
   - 脚本使用 `--download-archive` 防止重复下载、`--lazy-playlist --break-on-reject` 在遇到早于范围的视频时提前停止、`--concurrent-fragments 4` 并发下载单个视频的媒体分片，并保存 `.info.json`；格式固定为 `bv*+ba/b`（原 `best[ext=mp4]/best` 在 SABR 下会报 Requested format is not available，已废弃）。
   - 它会把 Node.js 传给 yt-dlp，避免“未找到支持的 JavaScript runtime”导致 YouTube 格式缺失。
   - yt-dlp 解析：先试 `which yt-dlp`，再探测 `Roaming/Python/.../Scripts/yt-dlp.exe`，均不存在则一次性回退至 `python -m yt_dlp`，不在常规与回退间反复失败。
   - `--break-on-reject` 在到达日期下界时会让 yt-dlp 返回非零码；脚本只将该有明确标记、且不含 `ERROR:` 的预期边界停止视为成功，不能以 `|| exit 0` 等方式吞掉真实下载错误。
   - 保存到本次运行输出目录 `<daily_dir>/YYYYMMDD/视频标题 [视频ID]/[视频ID].扩展名`：**目录名**带标题便于人看（下游以目录名为基准命名 `.md`），**目录内的媒体与 `.info.json` 一律用 `[ID].ext` 短名**。双重原因：① 本机 Windows `LongPathsEnabled=0`，长中文标题下「目录全名 + 同名文件 + .info.json」超过 260 字符，yt-dlp 会报 `Cannot write video metadata to JSON file` 而直接丢失该条；② 转写稿/清洗版/结构化笔记的文件名都是「目录全名 + 后缀」，路径里目录名出现两次，目录名过长会让 `_清洗版.md` / `_结构化笔记.md` 也写不进去。脚本会自动按 `<daily_dir>` 实际深度算出标题可用字符数（本仓库约 73）并用 `%(title).<N>s`（按字符，不是按字节 `B`）截断。不要手动叠加 `--trim-filenames`，也不要改回 `%(title).120B`。
3. 调用 `process_video_transcripts.py` 对本次运行输出目录内每个已有 `.info.json` 且尚无同名 `.md` 的视频批量转写：
   - 最多 3 路并发；单个失败不取消其他任务。
   - 成功后目录内只保留 Markdown（脚本已处理音频/视频/`.info.json`/字幕清理）；失败项保留原始文件供下次重试。
   - 同名 Markdown 已存在时跳过。
4. 判断本次新增数量：如果没有新视频、也没有待补转写的内容，告知用户没有新内容，不要为了生成文件而凭空总结。
4.5 **文稿清洗（规则层 + LLM 层）**：调用 `scripts/clean_transcript.py --daily-dir <日期目录>`，为每份转写稿产出同目录的 `视频标题 [视频ID]_清洗版.md`。
   - 规则层（纯 Python、免费、确定性）：删语气词（啊/呃/嗯/那…）、emoji、日文假名乱码、句首拉丁噪声词（So./No./OK.）、ASR 自我重复与重复标点。
   - 规则层同时清频道自身的推广噪声（`PROMO_SPANS` / `PROMO_SENTENCE_MARKERS`）：片头片尾的「解读君财经解读的第一媒体…关注推特…苹果播客」标语、播客订阅号召、券商开户/打新/港卡/入金广告（含 BIT 券商整段口播）。这类话术常被 ASR 塞进正文句中，且变体极多（推测/推课/腿特/spotyify 等），所以是「先剥片段、再丢残留整句」两遍；原始转写稿不动。
   - LLM 层：修 ASR 错字（验冷→液冷、民意GDP→名义GDP）、删口误残句、切自然段落；**严禁**概括、改写、删观点、加小标题。
   - 健全性校验：LLM 输出须落在规则稿的 55%–115% 体积区间，超界即拒收（防模型偷偷做摘要），保留规则稿待下次重试。
   - `--rules-only` 可跳过 LLM 层；`--force` 可覆盖重跑；默认模型 `opendesign/deepseek-v4.1-flash`，可用 `YOUTUBE_CLEAN_MODEL` 覆盖。
5. 枚举本次运行输出目录下"目录名和转写 Markdown 文件名均以 `[视频ID]` 结尾"的视频转写稿；不要把结构化笔记、清洗版（`_清洗版.md`）误当成原始转写稿。
6. 每份新转写稿完成后，交给一个独立 subagent（可用 `worker` 或 `delegate`，不可用 `default`）完整阅读并写入同目录的 `视频标题 [视频ID]_结构化笔记.md`；最多同时运行 3 个视频阅读 subagent。
   - **输入优先用 `_清洗版.md`**（已删语气词、修错字、分好段），缺失时回落原转写稿；绝不能把两份同时喂给模型。
   - 给 subagent 最小必要上下文，只提供转写稿路径、笔记路径和下文“固定结构化笔记结构及写作要求”；不要把当前长对话完整复制给它。每份笔记控制在约 1800-3000 个中文字符。
   - subagent 必须完整阅读转写稿，但不得代写最终每日总结；主 Agent 负责汇总各视频的“核心结论”。初稿应以一次 `write` 写入；后续改稿时先重新读取目标文件，单次 `edit` 的每个 `oldText` 都必须存在于**调用前的同一版本**，且各编辑区间不能重叠。存在前后依赖的改动必须拆成多次 `edit`。这样避免 `Could not find edits[n]` 造成假失败。subagent 失败时由主 Agent 直接阅读该转写稿兜底，不阻塞其他视频。
   - 转写产物命名已修复：`process_video_transcripts.py` 不再用截断的 `media.stem`，改以目录名 `视频标题 [ID]` 确保 `[ID]` 后缀，若遇旧截断产物会自动重命名。
7. 主 Agent 真实阅读全部结构化笔记的“核心结论”；对核心结论中关键、矛盾、含糊或高影响判断回查原始转写稿，并用标题、视频 ID、发布日期和来源 URL 核验来源。
8. 按下面的“固定每日总结结构”撰写 `<daily_dir>/YYYYMMDD/YYYYMMDD_解读君视频总结.md`。本地管线中一句话提炼由 `scripts/generate_tldr_via_pi_print.py` 生成并缓存于同目录 `.tldr.json`，再由 `scripts/build_daily_summary.py` 拼入；交互式执行时主 Agent 可亲写一句话，但须遵守同样的“严格基于本视频核心结论”约束。
9. 保存后回复用户：新视频数、成功转写数、结构化笔记数、总结路径、主要结论；下载或转写失败时列出失败项，说明已保留原始文件供下次重试。
10. GitHub 上传与 GitHub Pages 部署：
   - 先构建全站静态页面：`python scripts/build_reader.py`。该命令会更新根目录 `index.html`、各日期目录的 `index.html`，并把最新日期加入历史导航。
   - 每日页（`daily/YYYYMMDD/index.html`，含历史日期页）每条视频的标题区都带一个「做 B 站视频」勾选框，**默认不勾**（区别于邮件页默认全勾），带 `data-vid` / `data-title` / `data-date`（=运行目录名 YYYYMMDD）/ 可选 `data-publish-date`；页面底部「做成 B 站视频」导出区是只读 textarea + 「复制 JSON」按钮，勾选变化实时刷新 JSON，固定格式 `{"action":"make_bilibili_videos","items":[{"vid":"...","title":"...","date":"20261216"}]}`，只含已勾选项；未勾选任何项时 textarea 显示提示语而非空 JSON。纯静态内联 JS/CSS，`file://` 本地打开与 GitHub Pages 都可用；根目录 `index.html` 的历史卡片不加勾选框。
   - 交互协议：主人把这段 JSON 贴回天天（管家 bot）对话后，天天即按 `items` 逐条调 `report-to-bilibili`，每条做成一支 B 站视频并发布；`date` 是运行目录名，用来在 `daily/<date>/` 下按 `[vid]` 找该条的转写稿/结构化笔记；没有本段 JSON（或 textarea 仍为提示语）就不做视频。模板在 `scripts/build_reader.py` 的 `render_day_page`（JS/CSS 常量 `DAY_UI_JS` / `DAY_UI_CSS`），改这里会重建全部日期页。
   - 检查 `git status --short` 和 `git diff --stat`，确认只包含本次日报、下载归档、结构化笔记/总结、静态页面及本技能必要变更；不要提交原始视频、音频或 `.info.json`（这些由 `.gitignore` 排除）。
   - 提交并推送到主分支：
     ```bash
     git add daily/ .pi/skills/youtube-digest/.youtube_download_archive.txt index.html .pi/skills/youtube-digest/SKILL.md
     git commit -m "daily: YYYYMMDD local update"
     git push origin main
     ```
     若没有变更则跳过 commit/push；若 `git push` 失败，保留本地现场并向用户报告，不得用 `|| true` 吞掉错误。
   - 本仓库的 GitHub Pages 当前从 `main` 分支根目录发布；推送成功后等待 Pages 构建，再核验 `https://jst-well-dan.github.io/finance-daily-digest/` 及 `.../daily/YYYYMMDD/index.html` 可访问。可用 `gh api repos/Jst-Well-Dan/finance-daily-digest/pages` 查看 Pages 状态；若无 `gh`，至少用远程 commit 和网页 HTTP 响应核验。
   - `.github/workflows.disabled/daily.yml` 是停用的实验性全链路工作流，不应在未确认所需 Secrets、模型与脚本路径前直接启用；当前日报的上传与部署以本地生成 HTML 后 `git push origin main` 触发仓库既有 Pages 发布为准。

## 固定结构化笔记结构及写作要求

```markdown
# 结构化笔记｜视频标题

## 1. 核心结论
<!-- 3–5 条；每条包含结论及适用条件/边界。此节将被每日总结原样引用。 -->

## 2. 专家观点与逻辑链
### 观点 1：主题名称
- **观点归属：** 嘉宾 / 机构。
- **结论：** 其明确看多、看空、谨慎或中性什么。
- **前提事实：** 支撑观点的视频事实性陈述；标明是否待核验。
- **推导逻辑：** `前提 A → 变化 B → 盈利/估值/风险 C → 观点结论`
- **隐含假设：**
- **反例 / 证伪条件：**

> 排版硬要求：观点标题行（###）与字段列表之间必须空一行；每个字段独立占一行 `- ` 列表；禁止把多个字段合并写进同一段落。

## 3. 投资研究指引
> 记录视频所表达的研究方向，不构成买卖建议；没有明确投资含义时如实写“未给出可执行指引”。

| 主题 / 对象 | 视频隐含或明确的方向 | 为什么 | 正向验证信号 | 风险 / 失效信号 | 需补的证据 |
|---|---|---|---|---|---|
```

写作要求：

- 完整阅读转写稿。清楚区分“嘉宾观点”和“Agent 对其逻辑的整理”；不得将两者写成事实。
- “核心结论”须为可独立阅读的 3–5 条短结论，表达准确、保留条件与不确定性，不包含来源列表；除格式微调外，主 Agent 应将其原样放入每日总结。
- “专家观点与逻辑链”必须展示从前提到结论的推导，并写明隐含假设、反例或证伪条件；不要再按“宏观/策略/行业/公司”机械分类。
- “投资研究指引”只在视频提供了明确的方向与逻辑时填写。公司或资产仅被顺带提及时，不得伪造研究结论；用验证/失效条件替代买入、卖出、目标价或配置比例式建议。
- 转写中的人名、公司名、金额、百分比、政策条文和时间表优先回看原视频或一手文件；发现语义突变、疑似串入文本或转写错误，须从核心结论中剔除。

## 固定每日总结结构

```markdown
# 解读君视频摘要

## 1. 视频标题

> 一句话：本期最值得投资者知道的一句话提炼（管线经 pi 由核心结论生成，缓存于 `.tldr.json`）。

<!-- 原样复制该视频结构化笔记的“核心结论”章节。 -->

## 2. 视频标题

> 一句话：本期最值得投资者知道的一句话提炼。

<!-- 原样复制该视频结构化笔记的“核心结论”章节。 -->
```

每日总结只包含每篇视频的标题、一句话提炼和结构化笔记的“核心结论”。一句话提炼必须严格基于该视频核心结论，不得引入结论之外的信息，更不得跨视频综合；除此之外不得加入统计范围、来源元信息、跨视频综合结论、主题重组、后续跟踪清单、投资研究指引、参考视频段落或其他内容。



## 与帖子技能的关系

`xiaoe-fetch-and-summarize`（帖子+股票池）和本技能相互独立，可以任意顺序、任意时间单独触发，不共享状态，也不互相阻塞。两者的产出都落在同一个 `<daily_dir>/YYYYMMDD/` 目录下，互不覆盖（文件名不同）。
