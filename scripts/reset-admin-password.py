#!/usr/bin/env python3
"""重置某个管理员账号的密码（忘记密码时的应急入口）。

用法（在服务器上，以 root 或 kv 用户运行）：

    sudo /opt/kv/.venv/bin/python /opt/kv/scripts/reset-admin-password.py --username admin

密码通过交互输入，不出现在 shell 历史和进程参数里。
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import db
from app.core import passwords
from app.services import auth


def main() -> int:
    parser = argparse.ArgumentParser(description="重置 KV 管理员密码")
    parser.add_argument("--username", help="管理员用户名；只有一个账号时可省略")
    args = parser.parse_args()

    if os.geteuid() not in (0,):
        print("提示：建议以 root 运行，否则可能没有数据库写权限。", file=sys.stderr)

    db.init_db()
    username = (args.username or "").strip()
    if not username:
        users = auth.list_users()
        if len(users) != 1:
            print("存在多个管理员，请用 --username 指定：", ", ".join(u["username"] for u in users))
            return 2
        username = users[0]["username"]

    row = db.query_one("SELECT id FROM users WHERE username = ?", (username,))
    if row is None:
        print(f"找不到用户：{username}", file=sys.stderr)
        return 1

    first = getpass.getpass("新密码：")
    second = getpass.getpass("再输入一次：")
    if first != second:
        print("两次输入不一致。", file=sys.stderr)
        return 1
    problem = passwords.password_problem(first)
    if problem:
        print(problem, file=sys.stderr)
        return 1

    auth.reset_password(int(row["id"]), first)
    print(f"已重置 {username} 的密码，该账号的历史会话已全部注销。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
