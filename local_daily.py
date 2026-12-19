#!/usr/bin/env python3
"""本机每日流程（WorkBuddy automation 调用）。

生成文章 → 构建 HTML → 提交并推送 Pages → 等待页面上线 → 飞书私聊推送 → 标记已推送。

与 GitHub Actions 的 daily.yml 等价，但调度在本机、推送改为飞书私聊（lark-cli）。
云端 workflow 的定时已停，只保留手动触发（workflow_dispatch）作兜底。

关键差异（相对原来的云端流程）：
  - 飞书通道：群机器人 webhook → 私聊（--as user 发给 FEISHU_OPEN_ID）
  - 去重：沿用 state/<date>.json 的 feishu_pushed 标记，云端本机共用同一份仓库状态
  - 等待发布：用 Python urllib + sha256 校验，不依赖 curl/sha256sum

环境变量（前两项有默认值，一般不用改）：
  SITE_BASE_URL   页面根地址，默认 https://fanghongquan.github.io/english-daily
  FEISHU_OPEN_ID  接收私聊的 open_id，默认房鸿权
  LARK_CLI        lark-cli 可执行路径（Windows 下 Python 子进程调不到 Git Bash 的
                  wrapper，默认走 node + run.js 直调；设置此变量可覆盖）
  LLM 密钥由 secret.env 提供（envload 自动读），与云端 workflow 隔离

用法：
  python local_daily.py                      # 处理今天
  python local_daily.py --date 2026-12-19    # 指定日期
  python local_daily.py --force              # 强制重做（忽略去重标记）
  python local_daily.py --use-latest         # 不生成，用 articles/ 里最新一篇
  python local_daily.py --no-push            # 只生成+构建+提交，不发飞书（调试）
  python local_daily.py --dry-run            # 预演，不改文件、不提交、不发消息
"""
import argparse
import datetime
import hashlib
import os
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
DEFAULT_BASE = "https://fanghongquan.github.io/english-daily"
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


def git_push_with_retry(tries=3):
    """push 偶尔被网络重置，unattended 场景重试几次。"""
    for i in range(1, tries + 1):
        r = git("push", "origin", "main", check=False)
        if r.returncode == 0:
            log(f"git push 成功（第 {i} 次）")
            return
        log(f"git push 第 {i}/{tries} 次失败")
        if i < tries:
            time.sleep(5)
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


def feishu_notify(date, title, title_zh, url, open_id, lark):
    md = (f"## 📖 今日英语 · {date}\n\n"
          f"**{title}**\n\n"
          f"{title_zh}\n\n"
          f"约 500 词 · CET-4 难度 · 段段对照翻译 · 重点词标注音标\n\n"
          f"[▶ 开始今天的阅读]({url})")
    run([*lark_argv(lark), "im", "+messages-send",
         "--user-id", open_id, "--as", "user",
         "--markdown", md,
         "--idempotency-key", f"english-daily-{date}"],
        clean_node_env=True)
    log("飞书私聊已发送")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD，默认今天")
    ap.add_argument("--force", action="store_true", help="忽略去重标记，强制重做")
    ap.add_argument("--use-latest", action="store_true", help="不生成，用 articles/ 最新一篇")
    ap.add_argument("--no-push", action="store_true", help="不发飞书（调试用）")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不改任何东西")
    a = ap.parse_args()

    date = a.date or datetime.date.today().isoformat()
    datetime.date.fromisoformat(date)  # 格式不对直接抛错

    if not a.force and is_pushed(ROOT / "state", date):
        log(f"{date} 已推送过，跳过（state 去重）")
        return

    base = (os.environ.get("SITE_BASE_URL") or DEFAULT_BASE).rstrip("/")
    open_id = os.environ.get("FEISHU_OPEN_ID") or DEFAULT_OPEN_ID
    lark = os.environ.get("LARK_CLI") or "lark-cli"
    url = f"{base}/{date}.html"

    if a.dry_run:
        log(f"[dry-run] 日期={date} 文章={ROOT / 'articles' / (date + '.json')}")
        log(f"[dry-run] 构建 docs/{date}.html → commit/push → 等 {url} 上线")
        log(f"[dry-run] 飞书私聊发给 open_id={open_id}（--as user）")
        log("[dry-run] 结束，未修改任何文件、未发消息")
        return

    # 1. 生成 + 构建
    art = ROOT / "articles" / f"{date}.json"
    if a.use_latest:
        files = sorted((ROOT / "articles").glob("*.json"))
        if not files:
            raise SystemExit("articles/ 下没有文章")
        art = files[-1]
        date = art.stem
        url = f"{base}/{date}.html"
        log(f"改用最新文章：{date}")
    elif a.force or not art.exists():
        run([sys.executable, str(ROOT / "get_article.py"),
             "--source", "ai", "--date", date])
    if not art.exists():
        raise SystemExit(f"文章未生成：{art}")
    build.build(str(art))
    page = ROOT / "docs" / f"{date}.html"
    if not page.exists():
        raise SystemExit(f"页面未构建：{page}")
    log(f"已构建 {page}")

    # 2. 提交文章/页面并推送，触发 Pages 部署
    git("add", "articles", "docs", "state")
    git("commit", "-m", f"daily: {date}", check=False)  # 无改动时 exit 1，属正常
    git_push_with_retry()

    if a.no_push:
        log("--no-push：跳过等待发布与飞书推送")
        return

    # 3. 等页面真正上线（sha256 对比，确认线上就是刚推的版本）
    expected = hashlib.sha256(_normalize_bytes(page.read_bytes())).hexdigest()
    if not wait_published(url, expected):
        raise SystemExit(f"页面 3 分钟内未上线：{url}（下次备用时段会重试推送）")

    # 4. 飞书私聊
    data = json_load(art)
    feishu_notify(date, data.get("title", ""), data.get("title_zh", ""),
                  url, open_id, lark)

    # 5. 标记并回写 state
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
