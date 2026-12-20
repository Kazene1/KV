"""SQLite 数据访问层。

约定：
* 每个线程复用一条连接（uvicorn 单 worker 下，事件循环线程只有一条）；
  嵌套 ``with connect()`` 会拿到独立连接，避免内层事务改写外层。
* 所有 SQL 用参数绑定；拼接 SQL 只允许来自代码内的常量。
* 对外只暴露 ``query/query_one/execute/transaction/init_db``，业务层不碰 sqlite3 细节。
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, Sequence

from . import settings

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

_local = threading.local()
_bootstrap_lock = threading.Lock()


class _Connection(sqlite3.Connection):
    """``with connect()`` 结束时提交或回滚，但把连接留在当前线程复用。"""

    def __enter__(self):
        _local.depth = getattr(_local, "depth", 0) + 1
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.commit() if exc_type is None else self.rollback()
        finally:
            _local.depth = max(0, getattr(_local, "depth", 1) - 1)
        return False


def _open(pooled: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(settings.DB_PATH, timeout=15, factory=_Connection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn._kv_pooled = pooled  # type: ignore[attr-defined]
    return conn


def connect() -> sqlite3.Connection:
    """当前线程的数据库连接（可当上下文管理器使用）。"""
    if getattr(_local, "depth", 0):
        return _open(pooled=False)
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _open()
        _local.conn = conn
    return conn


def close_thread_connection() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        finally:
            _local.conn = None


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    conn = connect()
    with conn:
        yield conn


def init_db() -> None:
    """建表/索引（幂等）。"""
    with _bootstrap_lock:
        conn = connect()
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()


def query(sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
    return list(connect().execute(sql, params).fetchall())


def query_one(sql: str, params: Sequence[Any] = ()) -> Optional[sqlite3.Row]:
    return connect().execute(sql, params).fetchone()


def execute(sql: str, params: Sequence[Any] = ()) -> int:
    """执行写语句并提交，返回 lastrowid（无则为受影响行数）。"""
    conn = connect()
    cur = conn.execute(sql, params)
    conn.commit()
    return int(cur.lastrowid or cur.rowcount or 0)


def executemany(sql: str, rows: Iterable[Sequence[Any]]) -> None:
    conn = connect()
    conn.executemany(sql, rows)
    conn.commit()
