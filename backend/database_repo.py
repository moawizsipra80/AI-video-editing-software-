"""
Complete database repository with users, agent_steps, and per-user security.
"""
import os
import sqlite3
import json
import logging
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

logger = logging.getLogger("DatabaseRepository")


class DatabaseRepository(ABC):
    @abstractmethod
    def init_db(self, force_recreate: bool = False): pass

    # ---- Users ----
    @abstractmethod
    def create_user(self, username: str, email: str, hashed_password: str, user_id: Optional[str] = None) -> Dict[str, Any]: pass

    @abstractmethod
    def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]: pass

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]: pass

    # ---- Projects ----
    @abstractmethod
    def create_project(self, name: str, user_id: str, project_id: Optional[str] = None) -> Dict[str, Any]: pass

    @abstractmethod
    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]: pass

    @abstractmethod
    def list_projects_for_user(self, user_id: str) -> List[Dict[str, Any]]: pass

    # ---- Media Assets ----
    @abstractmethod
    def create_media_asset(self, project_id: str, storage_path: str, asset_id: Optional[str] = None, **kwargs) -> Dict[str, Any]: pass

    @abstractmethod
    def get_media_asset(self, asset_id: str) -> Optional[Dict[str, Any]]: pass

    @abstractmethod
    def update_media_asset(self, asset_id: str, **kwargs) -> Dict[str, Any]: pass

    # ---- Edit Jobs ----
    @abstractmethod
    def create_edit_job(self, project_id: str, user_id: str, input_asset_id: str, target_format: str, job_id: Optional[str] = None,
                        caption_color: str = "yellow", caption_enabled: int = 1, video_topic: str = "",
                        voiceover_script: str = "", caption_language: str = "english",
                        target_duration: Optional[int] = 30, input_asset_ids: Optional[str] = None) -> Dict[str, Any]: pass

    @abstractmethod
    def get_edit_job(self, job_id: str) -> Optional[Dict[str, Any]]: pass

    @abstractmethod
    def get_edit_job_for_user(self, job_id: str, user_id: str) -> Optional[Dict[str, Any]]: pass

    @abstractmethod
    def list_edit_jobs_for_user(self, user_id: str) -> List[Dict[str, Any]]: pass

    @abstractmethod
    def update_edit_job(self, job_id: str, **kwargs) -> Dict[str, Any]: pass

    # ---- Agent Steps ----
    @abstractmethod
    def upsert_agent_step(self, job_id: str, agent_name: str, status: str, progress: int, message: str = "", output: Optional[dict] = None) -> Dict[str, Any]: pass

    @abstractmethod
    def get_agent_steps(self, job_id: str) -> List[Dict[str, Any]]: pass


def _new_id() -> str:
    import uuid
    return uuid.uuid4().hex


class SQLiteDatabaseRepository(DatabaseRepository):
    def __init__(self, db_path: str = "database/projects.db"):
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.OperationalError:
            pass
        return conn

    def init_db(self, force_recreate: bool = False):
        conn = self._get_conn()
        c = conn.cursor()
        if force_recreate:
            for t in ["agent_steps", "edit_jobs", "media_assets", "projects", "users"]:
                c.execute(f"DROP TABLE IF EXISTS {t}")

        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                hashed_password TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS media_assets (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                storage_path TEXT NOT NULL,
                file_size INTEGER,
                width INTEGER,
                height INTEGER,
                duration REAL,
                fps REAL,
                orientation TEXT,
                created_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS edit_jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL,
                input_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
                output_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
                target_format TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                progress INTEGER NOT NULL DEFAULT 0,
                edit_plan TEXT,
                error_message TEXT,
                crop_suggestion TEXT,
                crop_confirmed INTEGER DEFAULT NULL,
                caption_color TEXT DEFAULT 'yellow',
                caption_enabled INTEGER DEFAULT 1,
                video_topic TEXT DEFAULT '',
                voiceover_script TEXT DEFAULT '',
                tts_voice TEXT DEFAULT 'aria',
                tts_speed REAL DEFAULT 1.0,
                tts_volume REAL DEFAULT 1.0,
                caption_language TEXT DEFAULT 'english',
                target_duration INTEGER DEFAULT 30,
                input_asset_ids TEXT DEFAULT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # Run column migration check for existing projects.db
        for col, col_type in [
            ("caption_color", "TEXT DEFAULT 'yellow'"),
            ("caption_enabled", "INTEGER DEFAULT 1"),
            ("video_topic", "TEXT DEFAULT ''"),
            ("voiceover_script", "TEXT DEFAULT ''"),
            ("tts_voice", "TEXT DEFAULT 'aria'"),
            ("tts_speed", "REAL DEFAULT 1.0"),
            ("tts_volume", "REAL DEFAULT 1.0"),
            ("caption_language", "TEXT DEFAULT 'english'"),
            ("target_duration", "INTEGER DEFAULT 30"),
            ("input_asset_ids", "TEXT DEFAULT NULL")
        ]:
            try:
                c.execute(f"ALTER TABLE edit_jobs ADD COLUMN {col} {col_type}")
            except sqlite3.OperationalError:
                pass  # column already exists

        c.execute("""
            CREATE TABLE IF NOT EXISTS agent_steps (
                id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES edit_jobs(id) ON DELETE CASCADE,
                agent_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                progress INTEGER NOT NULL DEFAULT 0,
                message TEXT DEFAULT '',
                output TEXT DEFAULT '{}',
                updated_at TEXT NOT NULL,
                UNIQUE(job_id, agent_name)
            )
        """)
        conn.commit()
        conn.close()

    # ---- Users ----
    def create_user(self, username: str, email: str, hashed_password: str, user_id: Optional[str] = None) -> Dict[str, Any]:
        uid = user_id or _new_id()
        now = datetime.now(timezone.utc).isoformat()
        conn = self._get_conn()
        try:
            conn.execute(
                "INSERT INTO users (id, username, email, hashed_password, created_at) VALUES (?, ?, ?, ?, ?)",
                (uid, username, email, hashed_password, now)
            )
            conn.commit()
        except sqlite3.IntegrityError as e:
            raise ValueError(f"Username or email already exists: {e}")
        finally:
            conn.close()
        return self.get_user_by_id(uid)

    def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    # ---- Projects ----
    def create_project(self, name: str, user_id: str, project_id: Optional[str] = None) -> Dict[str, Any]:
        pid = project_id or _new_id()
        now = datetime.now(timezone.utc).isoformat()
        conn = self._get_conn()
        conn.execute(
            "INSERT INTO projects (id, name, user_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (pid, name, user_id, now, now)
        )
        conn.commit()
        conn.close()
        return self.get_project(pid)

    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def list_projects_for_user(self, user_id: str) -> List[Dict[str, Any]]:
        conn = self._get_conn()
        rows = conn.execute("SELECT * FROM projects WHERE user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ---- Media Assets ----
    def create_media_asset(self, project_id: str, storage_path: str, asset_id: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        aid = asset_id or _new_id()
        now = datetime.now(timezone.utc).isoformat()
        conn = self._get_conn()
        conn.execute(
            """INSERT INTO media_assets (id, project_id, storage_path, file_size, width, height, duration, fps, orientation, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (aid, project_id, storage_path, kwargs.get("file_size"), kwargs.get("width"),
             kwargs.get("height"), kwargs.get("duration"), kwargs.get("fps"), kwargs.get("orientation"), now)
        )
        conn.commit()
        conn.close()
        return self.get_media_asset(aid)

    def get_media_asset(self, asset_id: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def update_media_asset(self, asset_id: str, **kwargs) -> Dict[str, Any]:
        conn = self._get_conn()
        clauses = [f"{k} = ?" for k in kwargs]
        params = list(kwargs.values()) + [asset_id]
        conn.execute(f"UPDATE media_assets SET {', '.join(clauses)} WHERE id = ?", params)
        conn.commit()
        conn.close()
        return self.get_media_asset(asset_id)

    # ---- Edit Jobs ----
    def create_edit_job(self, project_id: str, user_id: str, input_asset_id: str, target_format: str, job_id: Optional[str] = None,
                        caption_color: str = "yellow", caption_enabled: int = 1, video_topic: str = "",
                        voiceover_script: str = "", caption_language: str = "english",
                        target_duration: Optional[int] = 30, input_asset_ids: Optional[str] = None,
                        tts_voice: str = "aria", tts_speed: float = 1.0,
                        tts_volume: float = 1.0) -> Dict[str, Any]:
        jid = job_id or _new_id()
        now = datetime.now(timezone.utc).isoformat()
        conn = self._get_conn()
        conn.execute(
            """INSERT INTO edit_jobs (id, project_id, user_id, input_asset_id, target_format, status, progress, created_at, updated_at,
                                      caption_color, caption_enabled, video_topic, voiceover_script, caption_language,
                                      target_duration, input_asset_ids, tts_voice, tts_speed, tts_volume)
               VALUES (?, ?, ?, ?, ?, 'PENDING', 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (jid, project_id, user_id, input_asset_id, target_format, now, now,
             caption_color, caption_enabled, video_topic, voiceover_script, caption_language,
             target_duration, input_asset_ids, tts_voice, tts_speed, tts_volume)
        )
        conn.commit()
        conn.close()
        return self.get_edit_job(jid)

    def get_edit_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        conn = self._get_conn()
        row = conn.execute("SELECT * FROM edit_jobs WHERE id = ?", (job_id,)).fetchone()
        conn.close()
        if not row:
            return None
        job = dict(row)
        # Parse JSON fields
        for field in ["edit_plan", "crop_suggestion"]:
            if job.get(field) and isinstance(job[field], str):
                try:
                    job[field] = json.loads(job[field])
                except Exception:
                    pass
        return job

    def get_edit_job_for_user(self, job_id: str, user_id: str) -> Optional[Dict[str, Any]]:
        job = self.get_edit_job(job_id)
        if job and job.get("user_id") == user_id:
            return job
        return None

    def list_edit_jobs_for_user(self, user_id: str) -> List[Dict[str, Any]]:
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM edit_jobs WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def update_edit_job(self, job_id: str, **kwargs) -> Dict[str, Any]:
        if "updated_at" not in kwargs:
            kwargs["updated_at"] = datetime.now(timezone.utc).isoformat()
        conn = self._get_conn()
        clauses, params = [], []
        for k, v in kwargs.items():
            clauses.append(f"{k} = ?")
            params.append(json.dumps(v) if isinstance(v, (dict, list)) else v)
        params.append(job_id)
        conn.execute(f"UPDATE edit_jobs SET {', '.join(clauses)} WHERE id = ?", params)
        conn.commit()
        conn.close()
        return self.get_edit_job(job_id)

    # ---- Agent Steps ----
    def upsert_agent_step(self, job_id: str, agent_name: str, status: str, progress: int, message: str = "", output: Optional[dict] = None) -> Dict[str, Any]:
        sid = _new_id()
        now = datetime.now(timezone.utc).isoformat()
        output_str = json.dumps(output or {})
        conn = self._get_conn()
        conn.execute("""
            INSERT INTO agent_steps (id, job_id, agent_name, status, progress, message, output, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id, agent_name) DO UPDATE SET
                status=excluded.status, progress=excluded.progress,
                message=excluded.message, output=excluded.output, updated_at=excluded.updated_at
        """, (sid, job_id, agent_name, status, progress, message, output_str, now))
        conn.commit()
        conn.close()
        return self.get_agent_steps(job_id)

    def get_agent_steps(self, job_id: str) -> List[Dict[str, Any]]:
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM agent_steps WHERE job_id = ? ORDER BY updated_at ASC", (job_id,)
        ).fetchall()
        conn.close()
        steps = []
        for r in rows:
            s = dict(r)
            try:
                s["output"] = json.loads(s.get("output", "{}"))
            except Exception:
                s["output"] = {}
            steps.append(s)
        return steps


# ---- Singleton Factory ----
_db_instance = None

def get_db() -> DatabaseRepository:
    global _db_instance
    if _db_instance is None:
        db_type = os.getenv("DATABASE_TYPE", "sqlite").lower()
        if db_type == "postgres":
            from backend.database_repo_postgres import PostgresDatabaseRepository
            _db_instance = PostgresDatabaseRepository(os.getenv("DATABASE_URL"))
        else:
            _db_instance = SQLiteDatabaseRepository()
    return _db_instance
