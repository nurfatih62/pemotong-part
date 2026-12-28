"""Penyimpanan SQLite: simpan otomatis, riwayat proyek, dan status tiap part."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from .state import ProjectState


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._migrate()

    # ------------------------------------------------------------- skema
    def _migrate(self):
        c = self._conn
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS projects(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT 'Serial',
                status TEXT NOT NULL DEFAULT 'draft',
                video_path TEXT NOT NULL DEFAULT '',
                state_json TEXT NOT NULL DEFAULT '{}',
                output_dir TEXT NOT NULL DEFAULT '',
                total_parts INTEGER NOT NULL DEFAULT 0,
                finished_parts INTEGER NOT NULL DEFAULT 0,
                step INTEGER NOT NULL DEFAULT 1,
                thumb TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS renders(
                project_id INTEGER NOT NULL,
                part_index INTEGER NOT NULL,
                signature TEXT NOT NULL,
                file_path TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                error TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY(project_id, part_index)
            );
            """
        )
        c.commit()

    def _exec(self, sql, args=()):
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur

    def _query(self, sql, args=()):
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    # --------------------------------------------------------------- meta
    def meta_get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        rows = self._query("SELECT value FROM meta WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def meta_set(self, key: str, value: str):
        self._exec(
            "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    # ----------------------------------------------------------- projects
    def create_project(self, state: ProjectState, status: str = "draft",
                       output_dir: str = "", total_parts: int = 0) -> int:
        now = _now()
        cur = self._exec(
            """INSERT INTO projects(title, kind, status, video_path, state_json, output_dir,
                                    total_parts, finished_parts, step, thumb, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (state.title, state.kind, status, state.video_path,
             json.dumps(state.to_dict(), ensure_ascii=False), output_dir,
             int(total_parts), 0, int(state.step), "", now, now),
        )
        return int(cur.lastrowid)

    def save_state(self, pid: int, state: ProjectState, status: Optional[str] = None,
                   output_dir: str = "", total_parts: int = 0, finished_parts: Optional[int] = None):
        sets = ["title=?", "kind=?", "video_path=?", "state_json=?", "output_dir=?",
                "total_parts=?", "step=?", "updated_at=?"]
        args = [state.title, state.kind, state.video_path,
                json.dumps(state.to_dict(), ensure_ascii=False), output_dir,
                int(total_parts), int(state.step), _now()]
        if status is not None:
            sets.append("status=?")
            args.append(status)
        if finished_parts is not None:
            sets.append("finished_parts=?")
            args.append(int(finished_parts))
        args.append(int(pid))
        self._exec(f"UPDATE projects SET {', '.join(sets)} WHERE id=?", args)

    def set_status(self, pid: int, status: str, finished_parts: Optional[int] = None,
                   total_parts: Optional[int] = None):
        sets = ["status=?", "updated_at=?"]
        args = [status, _now()]
        if finished_parts is not None:
            sets.append("finished_parts=?")
            args.append(int(finished_parts))
        if total_parts is not None:
            sets.append("total_parts=?")
            args.append(int(total_parts))
        args.append(int(pid))
        self._exec(f"UPDATE projects SET {', '.join(sets)} WHERE id=?", args)

    def set_thumb(self, pid: int, thumb: str):
        self._exec("UPDATE projects SET thumb=? WHERE id=?", (thumb, int(pid)))

    def get_project(self, pid: int) -> Optional[dict]:
        rows = self._query("SELECT * FROM projects WHERE id=?", (int(pid),))
        return dict(rows[0]) if rows else None

    def list_projects(self) -> list[dict]:
        """Daftar proyek (tanpa state_json) urut dari yang terakhir diubah."""
        rows = self._query(
            """SELECT id, title, kind, status, video_path, output_dir, total_parts,
                      finished_parts, step, thumb, created_at, updated_at
               FROM projects ORDER BY datetime(updated_at) DESC, id DESC"""
        )
        return [dict(r) for r in rows]

    def delete_project(self, pid: int):
        with self._lock:
            self._conn.execute("DELETE FROM renders WHERE project_id=?", (int(pid),))
            self._conn.execute("DELETE FROM projects WHERE id=?", (int(pid),))
            self._conn.commit()

    # ------------------------------------------------------------ renders
    def set_render(self, pid: int, part_index: int, signature: str, file_path: str,
                   status: str, error: str = ""):
        self._exec(
            """INSERT INTO renders(project_id, part_index, signature, file_path, status, error, updated_at)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(project_id, part_index) DO UPDATE SET
                 signature=excluded.signature, file_path=excluded.file_path,
                 status=excluded.status, error=excluded.error, updated_at=excluded.updated_at""",
            (int(pid), int(part_index), signature, file_path, status, error[:1000], _now()),
        )

    def renders_for(self, pid: int) -> dict:
        rows = self._query("SELECT * FROM renders WHERE project_id=?", (int(pid),))
        return {int(r["part_index"]): dict(r) for r in rows}

    def clear_renders(self, pid: int):
        self._exec("DELETE FROM renders WHERE project_id=?", (int(pid),))

    def close(self):
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except Exception:
                pass
