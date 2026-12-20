"""SQLite (WAL) data layer for KaAnubis Audio Workbench (KAW)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from platform_utils import venv_python

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
DB_PATH = BASE_DIR / "catalog.db"

DEFAULT_ENGINES: list[dict[str, str]] = [
    {
        "engine_id": "xray_librosa_010",
        "category": "xray",
        "version": "0.10.2",
        "venv_path": "engines/xray_librosa_010",
        "status": "MISSING",
        "hardware": "CPU",
    },
    {
        "engine_id": "master_pedalboard_v1",
        "category": "master",
        "version": "0.9.x",
        "venv_path": "engines/master_pedalboard_v1",
        "status": "MISSING",
        "hardware": "CPU",
    },
    {
        "engine_id": "stems_demucs_v4",
        "category": "stems",
        "version": "4.0.1",
        "venv_path": "engines/stems_demucs_v4",
        "status": "MISSING",
        "hardware": "CUDA",
    },
    {
        "engine_id": "stems_roformer_gpu",
        "category": "stems",
        "version": "bs-roformer",
        "venv_path": "engines/stems_roformer_gpu",
        "status": "MISSING",
        "hardware": "CUDA",
    },
    {
        "engine_id": "midi_basic_pitch",
        "category": "midi",
        "version": "0.4.x",
        "venv_path": "engines/midi_basic_pitch",
        "status": "MISSING",
        "hardware": "CPU",
    },
    {
        "engine_id": "bot_telegram",
        "category": "bot",
        "version": "aiogram-3",
        "venv_path": "engines/bot_telegram",
        "status": "MISSING",
        "hardware": "CPU",
    },
]


async def _connect() -> aiosqlite.Connection:
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL;")
    await conn.execute("PRAGMA synchronous=NORMAL;")
    await conn.execute("PRAGMA busy_timeout=5000;")
    await conn.execute("PRAGMA foreign_keys=ON;")
    return conn


async def init_db() -> None:
    conn = await _connect()
    try:
        await conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS assets (
                sha256 TEXT PRIMARY KEY,
                parent_sha256 TEXT,
                project_group TEXT DEFAULT 'Default Project',
                display_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                duration_sec REAL DEFAULT 0.0,
                sample_rate INTEGER DEFAULT 0,
                channels INTEGER DEFAULT 0,
                metadata_json TEXT DEFAULT '{}',
                recipe_json TEXT DEFAULT '{}',
                lyrics_text TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (parent_sha256) REFERENCES assets(sha256) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_sha256 TEXT NOT NULL,
                task_type TEXT NOT NULL,
                engine_id TEXT NOT NULL,
                params_hash TEXT NOT NULL,
                artifact_path TEXT NOT NULL,
                summary_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (asset_sha256) REFERENCES assets(sha256) ON DELETE CASCADE,
                UNIQUE(asset_sha256, task_type, engine_id, params_hash)
            );

            CREATE TABLE IF NOT EXISTS engines (
                engine_id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                version TEXT NOT NULL,
                venv_path TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'MISSING',
                hardware TEXT NOT NULL DEFAULT 'CPU',
                enabled INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS worker_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                engine_id TEXT NOT NULL,
                task_type TEXT NOT NULL,
                asset_sha256 TEXT,
                duration_ms INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS beat_grids (
                asset_sha256 TEXT PRIMARY KEY,
                bpm REAL DEFAULT 0.0,
                offset_sec REAL DEFAULT 0.0,
                multiplier REAL DEFAULT 1.0,
                beats_json TEXT DEFAULT '[]',
                markers_json TEXT DEFAULT '[]',
                updated_at TEXT NOT NULL,
                FOREIGN KEY (asset_sha256) REFERENCES assets(sha256) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_assets_parent ON assets(parent_sha256);
            CREATE INDEX IF NOT EXISTS idx_assets_group ON assets(project_group);
            CREATE INDEX IF NOT EXISTS idx_analyses_lookup
                ON analyses(asset_sha256, task_type, engine_id, params_hash);
            """
        )

        # Safe migration for existing DBs without `enabled` column
        cur = await conn.execute("PRAGMA table_info(engines)")
        cols = {row["name"] for row in await cur.fetchall()}
        if "enabled" not in cols:
            await conn.execute("ALTER TABLE engines ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")

        for eng in DEFAULT_ENGINES:
            venv_dir = BASE_DIR / eng["venv_path"]
            detected_status = "READY" if venv_python(venv_dir).exists() else eng["status"]
            await conn.execute(
                """
                INSERT INTO engines (engine_id, category, version, venv_path, status, hardware)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(engine_id) DO UPDATE SET
                    venv_path = excluded.venv_path,
                    status = CASE
                        WHEN status = 'INSTALLING' THEN status
                        ELSE excluded.status
                    END
                """,
                (
                    eng["engine_id"],
                    eng["category"],
                    eng["version"],
                    eng["venv_path"],
                    detected_status,
                    eng["hardware"],
                ),
            )
        await conn.commit()
    finally:
        await conn.close()


def _row_to_asset(row: aiosqlite.Row) -> dict[str, Any]:
    d = dict(row)
    for key in ("metadata_json", "recipe_json"):
        raw = d.get(key) or "{}"
        try:
            d[key.replace("_json", "")] = json.loads(raw)
        except json.JSONDecodeError:
            d[key.replace("_json", "")] = {}
    return d


async def get_asset(sha256: str) -> dict[str, Any] | None:
    conn = await _connect()
    try:
        cur = await conn.execute("SELECT * FROM assets WHERE sha256 = ?", (sha256,))
        row = await cur.fetchone()
        return _row_to_asset(row) if row else None
    finally:
        await conn.close()


async def upsert_asset(
    *,
    sha256: str,
    display_name: str,
    file_path: str,
    duration_sec: float = 0.0,
    sample_rate: int = 0,
    channels: int = 0,
    metadata: dict[str, Any] | None = None,
    recipe: dict[str, Any] | None = None,
    lyrics_text: str = "",
    parent_sha256: str | None = None,
    project_group: str = "Default Project",
) -> dict[str, Any]:
    existing = await get_asset(sha256)
    if existing is not None:
        return existing

    now = datetime.now(timezone.utc).isoformat()
    conn = await _connect()
    try:
        await conn.execute(
            """
            INSERT INTO assets (
                sha256, parent_sha256, project_group, display_name, file_path,
                duration_sec, sample_rate, channels, metadata_json, recipe_json,
                lyrics_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sha256,
                parent_sha256,
                project_group,
                display_name,
                file_path,
                duration_sec,
                sample_rate,
                channels,
                json.dumps(metadata or {}, ensure_ascii=False),
                json.dumps(recipe or {}, ensure_ascii=False),
                lyrics_text,
                now,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()

    asset = await get_asset(sha256)
    assert asset is not None
    return asset


async def list_assets() -> list[dict[str, Any]]:
    conn = await _connect()
    try:
        cur = await conn.execute("SELECT * FROM assets ORDER BY created_at DESC")
        rows = await cur.fetchall()
        return [_row_to_asset(r) for r in rows]
    finally:
        await conn.close()


async def update_lyrics(sha256: str, lyrics_text: str) -> bool:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "UPDATE assets SET lyrics_text = ? WHERE sha256 = ?",
            (lyrics_text, sha256),
        )
        await conn.commit()
        return cur.rowcount > 0
    finally:
        await conn.close()


async def update_project_group(sha256: str, project_group: str) -> bool:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "UPDATE assets SET project_group = ? WHERE sha256 = ?",
            (project_group, sha256),
        )
        await conn.commit()
        return cur.rowcount > 0
    finally:
        await conn.close()


async def update_asset_metadata(
    sha256: str,
    *,
    display_name: str | None = None,
    project_group: str | None = None,
    tags: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    asset = await get_asset(sha256)
    if not asset:
        return None
    meta = dict(asset.get("metadata") or {})
    if tags is not None:
        clean_tags = {str(k).strip(): str(v).strip() for k, v in tags.items() if str(k).strip()}
        meta["tags"] = clean_tags

    new_name = display_name.strip() if display_name and display_name.strip() else asset["display_name"]
    new_group = project_group.strip() if project_group and project_group.strip() else asset["project_group"]

    conn = await _connect()
    try:
        await conn.execute(
            """
            UPDATE assets
            SET display_name = ?, project_group = ?, metadata_json = ?
            WHERE sha256 = ?
            """,
            (new_name, new_group, json.dumps(meta, ensure_ascii=False), sha256),
        )
        await conn.commit()
    finally:
        await conn.close()
    return await get_asset(sha256)


async def delete_asset(sha256: str) -> dict[str, Any] | None:
    asset = await get_asset(sha256)
    if not asset:
        return None
    conn = await _connect()
    try:
        await conn.execute("DELETE FROM assets WHERE sha256 = ?", (sha256,))
        await conn.commit()
    finally:
        await conn.close()
    return asset


async def list_engines() -> list[dict[str, Any]]:
    conn = await _connect()
    try:
        cur = await conn.execute("SELECT * FROM engines ORDER BY category, engine_id")
        rows = await cur.fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            vpy = venv_python(BASE_DIR / "engines" / d["engine_id"])
            if d["status"] != "INSTALLING":
                d["status"] = "READY" if vpy.exists() else "MISSING"
            result.append(d)
        return result
    finally:
        await conn.close()


def _row_to_analysis(row: aiosqlite.Row) -> dict[str, Any]:
    d = dict(row)
    try:
        d["summary"] = json.loads(d.get("summary_json") or "{}")
    except json.JSONDecodeError:
        d["summary"] = {}
    return d


async def upsert_analysis(
    *,
    asset_sha256: str,
    task_type: str,
    engine_id: str,
    params_hash: str,
    artifact_path: str,
    summary: dict[str, Any],
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    conn = await _connect()
    try:
        await conn.execute(
            """
            INSERT INTO analyses (
                asset_sha256, task_type, engine_id, params_hash,
                artifact_path, summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(asset_sha256, task_type, engine_id, params_hash) DO UPDATE SET
                artifact_path = excluded.artifact_path,
                summary_json = excluded.summary_json,
                created_at = excluded.created_at
            """,
            (
                asset_sha256,
                task_type,
                engine_id,
                params_hash,
                artifact_path,
                json.dumps(summary, ensure_ascii=False),
                now,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()
    res = await get_analysis(asset_sha256, task_type, engine_id, params_hash)
    assert res is not None
    return res


async def get_analysis(
    asset_sha256: str, task_type: str, engine_id: str, params_hash: str
) -> dict[str, Any] | None:
    conn = await _connect()
    try:
        cur = await conn.execute(
            """
            SELECT * FROM analyses
            WHERE asset_sha256 = ? AND task_type = ? AND engine_id = ? AND params_hash = ?
            """,
            (asset_sha256, task_type, engine_id, params_hash),
        )
        row = await cur.fetchone()
        return _row_to_analysis(row) if row else None
    finally:
        await conn.close()


async def list_analyses_for_asset(asset_sha256: str) -> list[dict[str, Any]]:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "SELECT * FROM analyses WHERE asset_sha256 = ? ORDER BY created_at DESC",
            (asset_sha256,),
        )
        rows = await cur.fetchall()
        return [_row_to_analysis(r) for r in rows]
    finally:
        await conn.close()


async def list_children(parent_sha256: str) -> list[dict[str, Any]]:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "SELECT * FROM assets WHERE parent_sha256 = ? ORDER BY created_at ASC",
            (parent_sha256,),
        )
        rows = await cur.fetchall()
        return [_row_to_asset(r) for r in rows]
    finally:
        await conn.close()


async def get_asset_lineage(sha256: str) -> list[dict[str, Any]]:
    """Return full ancestry chain from root original to the given asset (inclusive)."""
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cur_sha: str | None = sha256
    while cur_sha and cur_sha not in seen:
        seen.add(cur_sha)
        node = await get_asset(cur_sha)
        if not node:
            break
        chain.append(node)
        cur_sha = node.get("parent_sha256")
    chain.reverse()
    return chain


async def set_engine_enabled(engine_id: str, enabled: bool) -> bool:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "UPDATE engines SET enabled = ? WHERE engine_id = ?",
            (1 if enabled else 0, engine_id),
        )
        await conn.commit()
        return cur.rowcount > 0
    finally:
        await conn.close()


async def set_engine_status(engine_id: str, status: str) -> bool:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "UPDATE engines SET status = ? WHERE engine_id = ?",
            (status, engine_id),
        )
        await conn.commit()
        return cur.rowcount > 0
    finally:
        await conn.close()


async def record_worker_run(
    *, engine_id: str, task_type: str, asset_sha256: str | None, duration_ms: int, status: str
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn = await _connect()
    try:
        await conn.execute(
            """
            INSERT INTO worker_runs (engine_id, task_type, asset_sha256, duration_ms, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (engine_id, task_type, asset_sha256, duration_ms, status, now),
        )
        await conn.commit()
    finally:
        await conn.close()


async def list_worker_runs(limit: int = 30) -> list[dict[str, Any]]:
    conn = await _connect()
    try:
        cur = await conn.execute(
            "SELECT * FROM worker_runs ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def get_beat_grid(asset_sha256: str) -> dict[str, Any] | None:
    conn = await _connect()
    try:
        cur = await conn.execute("SELECT * FROM beat_grids WHERE asset_sha256 = ?", (asset_sha256,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["beats"] = json.loads(d.pop("beats_json", "[]") or "[]")
        d["markers"] = json.loads(d.pop("markers_json", "[]") or "[]")
        return d
    finally:
        await conn.close()


async def upsert_beat_grid(
    *,
    asset_sha256: str,
    bpm: float,
    offset_sec: float = 0.0,
    multiplier: float = 1.0,
    beats: list[float] | None = None,
    markers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    conn = await _connect()
    try:
        await conn.execute(
            """
            INSERT INTO beat_grids (asset_sha256, bpm, offset_sec, multiplier, beats_json, markers_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(asset_sha256) DO UPDATE SET
                bpm = excluded.bpm,
                offset_sec = excluded.offset_sec,
                multiplier = excluded.multiplier,
                beats_json = excluded.beats_json,
                markers_json = excluded.markers_json,
                updated_at = excluded.updated_at
            """,
            (
                asset_sha256,
                float(bpm),
                float(offset_sec),
                float(multiplier),
                json.dumps(beats or [], ensure_ascii=False),
                json.dumps(markers or [], ensure_ascii=False),
                now,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()
    res = await get_beat_grid(asset_sha256)
    assert res is not None
    return res
