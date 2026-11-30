"""SQLite storage for sessions and save slots, plus the JSONL turn log."""

import json
import sqlite3
import threading
from collections import defaultdict, deque
from contextlib import closing
from pathlib import Path

TABLES = ("sessions", "saves")
DEBUG_TURNS_KEPT = 100


class Store:
    def __init__(self, db_path: str, log_path: str):
        self.db_path, self.log_path = Path(db_path), Path(log_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_lock = threading.Lock()
        self._recent = defaultdict(lambda: deque(maxlen=DEBUG_TURNS_KEPT))
        for table in TABLES:
            self._run(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, data TEXT NOT NULL)")

    def _run(self, sql: str, parameters=()):
        # `with connection` is one transaction: all or nothing.
        with closing(sqlite3.connect(self.db_path, timeout=10)) as connection, connection:
            return connection.execute(sql, parameters).fetchone()

    def get(self, session_id: str, table: str = "sessions") -> dict | None:
        row = self._run(f"SELECT data FROM {_checked(table)} WHERE id = ?", (session_id,))
        return json.loads(row[0]) if row else None

    def put(self, session_id: str, record: dict, table: str = "sessions") -> None:
        self._run(
            f"INSERT INTO {_checked(table)} (id, data) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET data = excluded.data",
            (session_id, json.dumps(record)),
        )

    def log_turn(self, session_id: str, entry: dict) -> None:
        with self._log_lock:
            self._recent[session_id].append(entry)
            with self.log_path.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"session_id": session_id, **entry}) + "\n")

    def recent_turns(self, session_id: str) -> list:
        with self._log_lock:
            return list(self._recent.get(session_id, []))

    def clear_turns(self, session_id: str) -> None:
        with self._log_lock:
            self._recent.pop(session_id, None)


def _checked(table: str) -> str:
    if table not in TABLES:
        raise ValueError(table)
    return table
