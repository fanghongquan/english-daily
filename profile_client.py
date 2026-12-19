#!/usr/bin/env python3
"""Failure-safe reader for the adaptive reading profile.

迁移后档案存 WorkBuddy 云数据库 learning_profile 表。本机 Python 脚本无法直接
访问云数据库，由 automation 的 agent 用 MCP 工具把档案导出到 state/profile.json，
本模块读这个本地快照；读取失败一律回退默认平衡档案，不影响每日生成。
"""
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROFILE_SNAPSHOT = ROOT / "state" / "profile.json"


def default_profile():
    return {
        "profile_version": 1,
        "target_mode": "balanced",
        "ability_score": 50.0,
        "observation_count": 0,
        "target_new_words": 6,
        "sentence_level": 3,
        "target_comprehension": "85%-90%",
        "trend": "stable",
        "updated_at": None,
    }


def _integer(value, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("invalid integer")
    if value < low or value > high:
        raise ValueError("integer out of bounds")
    return value


def _validated_profile(data):
    if not isinstance(data, dict):
        raise ValueError("profile response must be an object")
    profile = data.get("profile", data)   # 兼容 {"profile":{...}} 与裸对象
    if not isinstance(profile, dict):
        raise ValueError("profile must be an object")
    ability = profile.get("ability_score")
    if isinstance(ability, bool) or not isinstance(ability, (int, float)):
        raise ValueError("invalid ability score")
    if not 20 <= float(ability) <= 80:
        raise ValueError("ability score out of bounds")
    comprehension = profile.get("target_comprehension")
    if comprehension != "85%-90%":
        raise ValueError("invalid comprehension target")
    trend = profile.get("trend")
    if trend not in {"harder", "stable", "easier"}:
        raise ValueError("invalid trend")
    result = default_profile()
    result.update({
        "ability_score": float(ability),
        "observation_count": _integer(
            profile.get("observation_count"), 0, 100000),
        "target_new_words": _integer(
            profile.get("target_new_words"), 5, 8),
        "sentence_level": _integer(profile.get("sentence_level"), 1, 5),
        "target_comprehension": comprehension,
        "trend": trend,
        "updated_at": (
            profile.get("updated_at")
            if isinstance(profile.get("updated_at"), str) else None),
    })
    return result


def fetch_profile(path=None):
    """Return a validated profile, or a fresh balanced default on any error."""
    fallback = default_profile()
    p = Path(path) if path else PROFILE_SNAPSHOT
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return _validated_profile(data)
    except Exception as error:
        print(
            "⚠️ 学习档案读取失败（%s），使用默认平衡档案" % type(error).__name__,
            file=sys.stderr,
        )
        return fallback


def load_profile_from_env():
    """兼容旧调用名；环境变量 PROFILE_SNAPSHOT 可覆盖快照路径。"""
    return fetch_profile(os.environ.get("PROFILE_SNAPSHOT"))
