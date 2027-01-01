# 每日英语四级阅读 · 飞书推送

每天通过飞书机器人推一篇 CET-4 阅读文章。点开链接进入网页：
段段对照中文翻译，重点词加粗并标注美式音标，支持阅读进度、理解答题、
单词/短语加入墨墨，以及读完后的三级难度反馈。纯阅读，不含朗读/发音功能。

---

## 它长什么样

- 标题 + 中文标题 + 导读
- 顶部工具条：显示/隐藏中文翻译、显示/隐藏音标、夜间模式
- 每段英文下方紧跟中文翻译，可单独「中/英」切换
- 正文里的重点词蓝色加粗，后面跟着小号美式音标
- 双击单词或先点起始词再点结束词，把单词/短语加入墨墨
- 理解自测完成后显示得分、错题和解析
- 读完选择「有点简单 / 刚刚好 / 有点吃力」，用于小幅调整后续文章

先打开 `docs/2026-06-13.html` 看效果（用 Safari / Chrome）。

---

## 目录结构

```
english-daily/
├─ template.html          网页模板（阅读交互 + 口令解锁 + 云数据库读写）
├─ articles/
│   └─ 2026-06-13.json     一天一篇的文章数据（schema 见此文件）
├─ docs/                   构建产物：每天一个 HTML + index.html（发布到 WorkBuddy 站点）
├─ get_article.py          生成当日文章 JSON（AI 生成 / 抓取）
├─ build.py                把 JSON 渲染成网页（含云配置注入）
├─ local_daily.py          本机每日流程（prepare / notify 两阶段）
├─ cloud_sync.py           档案重算 + 墨墨队列的纯计算（agent 调用）
├─ profile_client.py       读 state/profile.json 的档案快照
├─ push_feishu.py          飞书私聊卡片（lark-cli）
├─ daily.py                旧的一键脚本（手动调试用）
└─ .github/workflows/daily.yml   GitHub Actions（定时已停，仅手动兜底）
```

---

## 部署：本机 WorkBuddy 调度 + WorkBuddy 云服务

当前架构（2026-12-19 起）：**调度在本机 WorkBuddy，网页发布到 WorkBuddy 站点，
后端数据存 WorkBuddy 云数据库**，不再依赖 GitHub Actions 定时、腾讯云 SCF/COS 和访问码。

- **调度**：WorkBuddy automation「每日英语阅读推送·WorkBuddy云服务版」每天 08:40 触发。
  本机需开机且 WorkBuddy 在运行，否则当天断更（automation 失败不会自动补推）。
- **网页**：发布在 `https://english-daily-38353.app.workbuddy.host/`，文章链接为
  `https://english-daily-38353.app.workbuddy.host/<日期>.html?sharecode=DNK5EAWV66`。
  **链接必须带 sharecode**，否则 403。站点由 automation 每天重新发布（`docs/` 目录）。
- **GitHub**：仓库仅作代码和历史文章的归档，`daily.yml` 的定时已停，保留手动触发兜底。
- **推送**：飞书私聊（lark-cli，发给房鸿权），不再是群机器人 webhook。

### 每日流程（automation 执行，分 6 步）

1. `state/` 去重，当天已推送则跳过。
2. 从云数据库读学习档案快照 → `state/profile.json`。
3. `python local_daily.py --stage prepare`：生成约 350 词文章、构建纯阅读版 HTML、提交 GitHub。
4. 重算学习档案（复用 `cloud_sync.py`）、处理墨墨待加词队列。
5. 用 sites 工具发布 `docs/` 到 WorkBuddy 站点。
6. `python local_daily.py --stage notify`：飞书私聊推送 + 标记已推送。

本机 Python 无云数据库凭证，第 2/4/5 步由 automation 的 agent 用 MCP 工具完成
（数据库用 `mode=migrate` 绕过 owner RLS，因为 agent 没有终端用户身份）。

### 本机配置

密钥和云配置写在 `secret.env`（已 gitignore，不进仓库）：
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`：LLM（deepseek-flash）。
- `CLOUD_ENDPOINT` / `CLOUD_OAUTH_RELAY` / `CLOUD_PUBLISHABLE_KEY`：WorkBuddy 云服务公开配置，
  构建时注入前端，用于 SDK 初始化和登录。
- `MAIMEMO_TOKEN`：墨墨开放 API token，仅本机 `cloud_sync.py` 使用，不下发前端。

---

## 飞书配置

推送走**飞书私聊**：lark-cli 以用户身份（`--as user`）发给 `FEISHU_OPEN_ID`
（默认房鸿权）。首次使用需飞书连接器已授权，user token 到期后需重新授权。
卡片里的「开始阅读」按钮跳转到当天带 sharecode 的网页。

### 自动任务的可靠性

每日任务先生成文章、重算档案、发布站点，确认发布成功后才推送飞书。
飞书明确返回成功后，任务才会在 `state/YYYY-MM-DD.json` 记录完成。
飞书推送失败时不会写成功状态，下次运行会重试；automation 无备用时段，也需人工处理或等次日。任一步失败都会报告错误，不会静默推送旧文章。

---

## 云端能力（WorkBuddy 云数据库 · 本机口令解锁）

网页工具条有「输入口令解锁」：输入口令（云账号 `english-reader-999999@mailto.plus` 的密码，
由 `template.html` 里的 `UNLOCK_ACCOUNT` 指定）即登录成功，登进后才能加生词和同步反馈。
会话由 SDK 存在浏览器 localStorage，**同一浏览器以后自动恢复，不用再输**；换设备或清缓存才需再输一次。
公开访客未解锁仍可正常阅读、答题（数据只留本机）。
数据存云数据库四张表（`forgetlib` / `feedback_events` / `learning_profile` / `maimemo_queue`），
按 owner 隔离，RLS 保障不串号。旧的腾讯云 SCF/COS、访问码和 WorkBuddy OAuth 登录均已废弃。

### 自适应阅读难度

每篇文章末尾有三级反馈。系统综合你的选择、首次答题得分、阅读完成情况和本篇单词/短语
操作数量，派生下一篇的新词数和句子复杂度目标（正文长度固定约 350 词，不随能力变化）。
目标是大约理解 85%–90%，同时每篇遇到 5–8 个值得学习的新词。

- 客户端**不上传具体单词或短语**，只上传不重复的操作数量。
- 加生词先写入 `maimemo_queue`，由每日任务经 `cloud_sync.py` 调墨墨 API 真正写入。
- 学习档案不可用时自动使用**默认平衡档案**，不会阻断每天发布。
- 正文长度由生成端强制 350–410 词，不随档案变化。

旧的 `SCF_DEPLOY.md` 是历史部署文档，仅作存档，当前不再使用。

---

## 内容来源

`get_article.py` 提供两种来源：

- `--source ai`（**默认，每日推送用这个**）：用大模型按四级难度现写一篇，配好翻译、
  重点词、音标，内容版权归你，零风险。配 `ANTHROPIC_API_KEY` 或任意 OpenAI 兼容
  key（DeepSeek、通义、Kimi 等都行）即可。正文固定 350-410 词，题材从内置的
  多领域题材库（`get_article.py` 顶部的 `TOPICS`）按日期轮换。
- `--source scrape`：抓取外刊/真题。**⚠️ 版权提醒**：四级真题、The Economist、
  China Daily 等多受版权保护，整篇抓取后转发推送可能侵权。合规做法二选一：
  1. 只抓**公共领域 / 知识共享**来源（VOA Learning English、维基百科节选、古登堡计划等）；
  2. 把抓来的文章当**素材**喂给大模型，让它改写+简化到四级难度后再用，并附原文出处。

  `gen_scrape()` 目前是占位实现，按上面思路自行接入即可。

> 2026-09-18~21 曾短暂改用「抓近期新闻 + AI 改写」（`--source news`，含 `news_source.py`）。
> 因为改写出的文章专有名词太多、读起来费劲，2026-09-22 整套移除，回到内置题材库轮换。

---

## 本地快速试跑

```bash
# 只构建网页、不推送（用现成的示例文章）
python build.py articles/2026-06-13.json
open docs/2026-06-13.html      # macOS；其他系统用浏览器打开

# 用 AI 生成今天的文章（密钥在 secret.env）
python get_article.py --source ai
python build.py

# 本机流程（automation 用的两阶段）
python local_daily.py --stage prepare            # 生成+构建+提交
python local_daily.py --stage notify             # 飞书+标记
python local_daily.py --date 2026-12-19 --force --dry-run   # 预演
```

---

## 想自定义

- **换话题 / 难度**：改 `get_article.py` 里的 `PROMPT`。
- **改样式 / 加功能**：改 `template.html`（CSS 在 `<style>`，逻辑在底部 `<script>`）。
- **加生词本 / 打卡**：网页里可以用 `localStorage` 存用户点过的词（模板已是纯前端，便于扩展）。
