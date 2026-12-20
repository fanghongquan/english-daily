#!/usr/bin/env python3
"""本机每日流程（WorkBuddy automation 调用，分阶段）。

两阶段（automation 用）：
  --stage prepare   生成文章 → 构建 HTML → 提交并推送 GitHub（归档）
                    之后由 agent 用 MCP 工具同步云端数据 + 用 sites 工具发布站点
  --stage notify    页面已发布后，发飞书私聊 → 标记已推送 → 回写 state

旧行为（手动调试用）：
  python local_daily.py               # all：生成+构建+提交+飞书+标记（不含站点发布）

关键架构：云端数据和站点发布都必须在 agent 侧用 MCP 工具完成，本机 Python 无凭证：
  - 云数据库：agent 用 workbuddy_cloudservice_db_* 读写
  - 站点发布：agent 用 workbuddy_sites_deploy 发布 docs/
  - 档案快照：agent 导出到 state/profile.json，get_article.py 通过 profile_client 读取

环境变量（有默认值，一般不用改）：
  SITE_BASE_URL   页面根地址，默认 https://english-daily-38353.app.workbuddy.host
  SITE_SHARECODE  分享访问码，默认 DNK5EAWV66（页面链接必须带）
  FEISHU_OPEN_ID  接收私聊的 open_id，默认房鸿权
  LARK_CLI        lark-cli 可执行路径（Windows 下 Python 子进程调不到 Git Bash 的
                  wrapper，默认走 node + run.js 直调；设置此变量可覆盖）
  LLM 密钥由 secret.env 提供（envload 自动读）

用法：
  python local_daily.py --stage prepare [--date YYYY-MM-DD] [--force]
  python local_daily.py --stage notify  [--date YYYY-MM-DD]
  python local_daily.py --date 2026-12-19 --use-latest   # 复用最新文章
  python local_daily.py --no-push            # 只生成+构建+提交，不发飞书
  python local_daily.py --dry-run            # 预演
"""
import argparse
import datetime
import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import envload

envload.load()
import build
from delivery_state import is_pushed, mark_pushed

ROOT = Path(__file__).resolve().parent
DEFAULT_BASE = "https://english-daily-38353.app.workbuddy.host"
DEFAULT_SHARECODE = "DNK5EAWV66"
DEFAULT_OPEN_ID = "ou_26298815490286f3fbe1121e20358119"
# lark-cli 的 Git Bash wrapper 在 Python(Windows CreateProcess) 下调不到，
# 而 .cmd 批处理会吞掉参数里的 & 。直接 node 跑 run.js 最稳。
LARK_RUN_JS = (Path.home() / ".workbuddy/binaries/node/cli-connector-packages/"
               "node_modules/@larksuite/cli/scripts/run.js")


def _find_node():
    """动态找 WorkBuddy 托管的 node.exe，避免把版本号写死。"""
    versions = Path.home() / ".workbuddy/binaries/node/versions"
    if versions.exists():
        candidates = sorted(versions.glob("*/node.exe"), reverse=True)
        if candidates:
            return candidates[0]
    return None


def lark_argv(lark: str):
    """返回可执行的 lark-cli 命令前缀。"""
    if os.environ.get("LARK_CLI"):
        return [lark]
    node = _find_node()
    if node and LARK_RUN_JS.exists():
        return [str(node), str(LARK_RUN_JS)]
    return ["lark-cli"]  # 非 Windows 兜底


def log(msg: str) -> None:
    print(f"[{datetime.datetime.now():%H:%M:%S}] {msg}", flush=True)


def run(argv, *, check=True, clean_node_env=False):
    log("$ " + " ".join(str(x) for x in argv))
    env = None
    if clean_node_env:
        # WorkBuddy 进程带 ELECTRON_RUN_AS_NODE / NODE_OPTIONS，会污染 node 子进程
        # （表现为 Electron 程序按纯 node 跑、或 --enable-logging 报 bad option）。
        env = os.environ.copy()
        env.pop("ELECTRON_RUN_AS_NODE", None)
        env.pop("NODE_OPTIONS", None)
    r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, env=env)
    if r.stdout:
        print(r.stdout, end="" if r.stdout.endswith("\n") else "\n")
    if r.stderr:
        print(r.stderr, end="" if r.stderr.endswith("\n") else "\n", file=sys.stderr)
    if check and r.returncode != 0:
        raise SystemExit(f"命令失败（exit {r.returncode}）：{argv[0]}")
    return r


def git(*args, check=True):
    return run(["git", *args], check=check)


# GitHub 的 DNS 有时被污染到不可达的 IP（2026-12-20 实测解析到 20.6.7.17 全超时）。
# push 失败时按候选 IP 逐个做 TLS 握手探测，选一个可达的写进 hosts 再试。
# 同一批 IP 会轮换被封，所以留多个候选、每次现测现选。
GITHUB_IPS = (
    "20.27.177.113", "20.200.245.247", "20.207.73.82", "20.29.134.23",
    "20.205.243.166",
)
HOSTS_MARKER = "# english-daily-github-ip"
HOSTS_PATH = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/drivers/etc/hosts"


def _probe_github(host: str, timeout: float = 5) -> bool:
    """能完成 github.com 的 TLS 握手才算通（按 github.com 校验证书，防劫持）。"""
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname="github.com"):
                return True
    except OSError:
        return False


def _is_github_mapping(line: str) -> bool:
    parts = line.split("#", 1)[0].split()
    return len(parts) >= 2 and parts[1].lower() == "github.com"


def _rewrite_hosts(text: str, ip: str) -> str:
    """去掉旧的 github.com 映射与我们的标记再追加新块，其余 hosts 内容原样保留。"""
    kept = [line for line in text.splitlines()
            if line.strip() != HOSTS_MARKER and not _is_github_mapping(line)]
    return "\n".join(kept).rstrip("\n") + f"\n{HOSTS_MARKER}\n{ip} github.com\n"


def _current_hosts_ip() -> str:
    try:
        lines = HOSTS_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for line in lines:
        parts = line.split("#", 1)[0].split()
        if len(parts) >= 2 and parts[1].lower() == "github.com":
            return parts[0]
    return ""


def _switch_hosts_ip(exclude: str = "") -> str:
    """探测候选 IP，把第一个可达的写进 hosts；失败返回空串（不改 hosts）。"""
    for ip in GITHUB_IPS:
        if ip == exclude or not _probe_github(ip):
            continue
        try:
            text = HOSTS_PATH.read_text(encoding="utf-8", errors="ignore") if HOSTS_PATH.exists() else ""
            HOSTS_PATH.write_text(_rewrite_hosts(text, ip), encoding="utf-8")
        except OSError as e:
            log(f"写 hosts 失败（{e}），保持原解析")
            return ""
        log(f"hosts 已把 github.com 指向可达 IP {ip}")
        return ip
    log("候选 GitHub IP 全部不可达")
    return ""


def git_push_with_retry(tries=5):
    """push 偶尔被网络重置/解析到不可达 IP，unattended 场景重试并自动换 IP。

    实测「TLS 探测通过」不等于 git 的 TCP 连接就能成（该 IP 会瞬时抖动），
    所以每次失败后都换一个没试过的可达候选 IP，而不是只在探测失败时才换。
    """
    if not _probe_github("github.com"):
        _switch_hosts_ip()
    for i in range(1, tries + 1):
        r = git("push", "origin", "main", check=False)
        if r.returncode == 0:
            log(f"git push 成功（第 {i} 次）")
            return
        log(f"git push 第 {i}/{tries} 次失败")
        if i < tries:
            time.sleep(5)
            _switch_hosts_ip(exclude=_current_hosts_ip())
    raise SystemExit("git push 连续失败，终止")


def _normalize_bytes(data: bytes) -> bytes:
    """统一行尾：本机 Windows 写 CRLF，GitHub Pages 返回 LF，直接比 sha256 会永远不等。"""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def page_sha256(url: str) -> str:
    with urllib.request.urlopen(url, timeout=15) as r:
        return hashlib.sha256(_normalize_bytes(r.read())).hexdigest()


def wait_published(url: str, expected: str, *, tries=18, delay=10) -> bool:
    """最多等 3 分钟，与云端 workflow 的 18×10s 保持一致。"""
    for i in range(1, tries + 1):
        try:
            if page_sha256(url) == expected:
                log(f"页面已上线（第 {i} 次检查）")
                return True
            log(f"第 {i}/{tries} 次：页面还没更新到新版本")
        except Exception as e:
            log(f"第 {i}/{tries} 次：{type(e).__name__} — {e}")
        if i < tries:
            time.sleep(delay)
    return False


def _article_fingerprint(art_path) -> str:
    """按文章内容出指纹做飞书幂等键后缀：同内容重试不重发，重写文章后可再发。"""
    data = json.loads(Path(art_path).read_text(encoding="utf-8"))
    raw = json.dumps([data.get("title"), data.get("paragraphs")],
                     ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


def feishu_notify(date, title, title_zh, url, open_id, lark, idem_key):
    md = (f"## 📖 今日英语 · {date}\n\n"
          f"**{title}**\n\n"
          f"{title_zh}\n\n"
          f"约 350 词 · CET-4 难度 · 段段对照翻译 · 重点词标注音标\n\n"
          f"[▶ 开始今天的阅读]({url})")
    run([*lark_argv(lark), "im", "+messages-send",
         "--user-id", open_id, "--as", "user",
         "--markdown", md,
         "--idempotency-key", idem_key],
        clean_node_env=True)
    log("飞书私聊已发送")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD，默认今天")
    ap.add_argument("--force", action="store_true", help="忽略去重标记，强制重做")
    ap.add_argument("--use-latest", action="store_true", help="不生成，用 articles/ 最新一篇")
    ap.add_argument("--no-push", action="store_true", help="不发飞书（调试用）")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不改任何东西")
    ap.add_argument("--stage", choices=("all", "prepare", "notify"), default="all",
                    help="all=全流程(旧行为); prepare=生成+构建+提交; notify=飞书+标记")
    a = ap.parse_args()

    date = a.date or datetime.date.today().isoformat()
    datetime.date.fromisoformat(date)  # 格式不对直接抛错

    if not a.force and is_pushed(ROOT / "state", date):
        log(f"{date} 已推送过，跳过（state 去重）")
        return

    base = (os.environ.get("SITE_BASE_URL") or DEFAULT_BASE).rstrip("/")
    sharecode = os.environ.get("SITE_SHARECODE", DEFAULT_SHARECODE)
    open_id = os.environ.get("FEISHU_OPEN_ID") or DEFAULT_OPEN_ID
    lark = os.environ.get("LARK_CLI") or "lark-cli"
    suffix = f"?sharecode={sharecode}" if sharecode else ""
    url = f"{base}/{date}.html{suffix}"

    if a.dry_run:
        log(f"[dry-run] 日期={date} 文章={ROOT / 'articles' / (date + '.json')}")
        log(f"[dry-run] 构建 docs/{date}.html → commit/push → 等 {url} 上线")
        log(f"[dry-run] 飞书私聊发给 open_id={open_id}（--as user）")
        log("[dry-run] 结束，未修改任何文件、未发消息")
        return

    art = ROOT / "articles" / f"{date}.json"
    page = ROOT / "docs" / f"{date}.html"

    if a.stage in ("all", "prepare"):
        # 1. 生成 + 构建
        if a.use_latest:
            files = sorted((ROOT / "articles").glob("*.json"))
            if not files:
                raise SystemExit("articles/ 下没有文章")
            art = files[-1]
            date = art.stem
            page = ROOT / "docs" / f"{date}.html"
            url = f"{base}/{date}.html{suffix}"
            log(f"改用最新文章：{date}")
        elif a.force or not art.exists():
            # 生成前先读档案快照（agent 已从云数据库导出到 state/profile.json）
            run([sys.executable, str(ROOT / "get_article.py"),
                 "--source", "ai", "--date", date])
        if not art.exists():
            raise SystemExit(f"文章未生成：{art}")
        build.build(str(art))
        if not page.exists():
            raise SystemExit(f"页面未构建：{page}")
        log(f"已构建 {page}")

        # 2. 提交文章/页面并推送（GitHub 继续作归档；发布由 agent 用 sites 工具做）
        git("add", "articles", "docs", "state")
        git("commit", "-m", f"daily: {date}", check=False)
        git_push_with_retry()
        log(f"prepare 完成：{date}（下一步：agent 同步云端数据 + 发布站点）")

        if a.stage == "prepare" or a.no_push:
            return

    # 3. notify 阶段：页面已由 agent 发布，直接发飞书 + 标记
    if not art.exists():
        raise SystemExit(f"文章不存在（先跑 --stage prepare）：{art}")
    data = json_load(art)
    feishu_notify(date, data.get("title", ""), data.get("title_zh", ""),
                  url, open_id, lark,
                  f"english-daily-{date}-{_article_fingerprint(art)}")

    mark_pushed(ROOT / "state", date, date, url)
    git("add", "state")
    git("commit", "-m", f"delivery: {date}", check=False)
    git_push_with_retry()
    log(f"全部完成：{url}")


def json_load(path):
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
