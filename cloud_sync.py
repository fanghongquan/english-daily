#!/usr/bin/env python3
"""云端数据同步的「纯计算」部分，由 automation 的 agent 调用。

架构：agent 用 MCP 数据库工具把数据读成 JSON 文件 → 本脚本做重算/墨墨调用 →
agent 用 MCP 把结果写回。这样本机 Python 不需要访问云数据库的凭证。

两个子命令：

  python cloud_sync.py recompute [--events <json>] [--out <json>]
      读 feedback_events 数组，复用 scf/index.py 的纯函数重算学习档案，
      输出公开档案 JSON（与原来 profile_get 的返回一致）。

  python cloud_sync.py maimemo [--words <json>] [--token-env MAIMEMO_TOKEN]
      读待加词数组，逐个调墨墨开放 API（token 来自本机环境变量/secret.env），
      输出每个词的结果。脚本本身不碰云数据库。

输入文件省略时从 stdin 读，输出文件省略时写 stdout。
失败时退出码非 0，错误写 stderr，不打印任何 token。
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import envload
envload.load()

import scf.index as scf


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(
        timespec="microseconds").replace("+00:00", "Z")


def cmd_recompute(events, now=None):
    """从不可变反馈事件重算档案，返回公开字段（与 SCF profile_get 一致）。"""
    now = now or _now()
    profile = scf._profile_from_events(events, now)
    return scf._public_profile(profile)


def cmd_maimemo(words, token=None):
    """逐个加词，返回 [{word, ok, dup?, total?, error?}]。"""
    token = token or os.environ.get("MAIMEMO_TOKEN", "")
    if not token:
        raise SystemExit("MAIMEMO_TOKEN 未配置（写在 secret.env）")
    results = []
    for word in words:
        word = (word or "").strip()
        if not word:
            continue
        try:
            r = scf.do_maimemo(token, word[:200])
            results.append({"word": word, **r})
        except Exception as e:
            results.append({"word": word, "ok": False,
                            "error": type(e).__name__})
    return results


def _read_json(path):
    if path and path != "-":
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return json.load(sys.stdin)


def _write_json(data, path):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if path and path != "-":
        Path(path).write_text(text, encoding="utf-8")
    else:
        print(text)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("recompute")
    p1.add_argument("--events", default="-", help="事件 JSON 数组文件，- 表示 stdin")
    p1.add_argument("--out", default="-")

    p2 = sub.add_parser("maimemo")
    p2.add_argument("--words", default="-", help="词数组 JSON 文件，- 表示 stdin")
    p2.add_argument("--out", default="-")

    a = ap.parse_args()
    if a.cmd == "recompute":
        events = _read_json(a.events)
        if not isinstance(events, list):
            raise SystemExit("events 必须是 JSON 数组")
        _write_json(cmd_recompute(events), a.out)
    elif a.cmd == "maimemo":
        words = _read_json(a.words)
        if not isinstance(words, list):
            raise SystemExit("words 必须是 JSON 数组")
        _write_json(cmd_maimemo(words), a.out)


if __name__ == "__main__":
    main()
