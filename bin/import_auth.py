#!/usr/bin/env python3
"""导入山姆会员登录态（可选，仅商品详情 queryDetail 需要）。

从 stdin 读 JSON：{"auth_token": "...", "uid": "..."}
写入 ~/.sams-cn/auth.json（0600），不回显凭证值。
auth_token/uid 的获取方法见项目文档；该路径已于 2026-12-21 真实账号验证通过（Stream 抓山姆 App 的 auth-token+uid 导入后 queryDetail 返回完整详情）；令牌有效期/互踢仍未验证，订单仍未做。
"""
import json
import os
import sys

AUTH_DIR = os.path.expanduser("~/.sams-cn")
AUTH_PATH = os.path.join(AUTH_DIR, "auth.json")


def main():
    raw = sys.stdin.read().strip()
    if not raw:
        print("stdin 为空：请传入 {\"auth_token\": \"...\", \"uid\": \"...\"}", file=sys.stderr)
        return 1
    try:
        data = json.loads(raw)
    except Exception as e:
        print("JSON 解析失败: %s" % e, file=sys.stderr)
        return 1
    token = str(data.get("auth_token") or data.get("auth-token") or "")
    uid = str(data.get("uid") or "")
    if not token:
        print("缺少 auth_token", file=sys.stderr)
        return 1
    os.makedirs(AUTH_DIR, mode=0o700, exist_ok=True)
    fd = os.open(AUTH_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"auth_token": token, "uid": uid}, f)
    os.chmod(AUTH_PATH, 0o600)
    print("已导入到 %s（0600），auth_token 长度 %d，uid %s" % (
        AUTH_PATH, len(token), "已提供" if uid else "未提供"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
