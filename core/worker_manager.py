"""Isolated CLI Worker Manager with CPU/GPU queues, caching & WS progress streaming."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Coroutine

import database

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent
CACHE_DIR = BASE_DIR / ".cache"
RENDERS_DIR = BASE_DIR / "renders"
WORKERS_DIR = CORE_DIR / "workers"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BroadcastFn = Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]


class WorkerManager:
    def __init__(self, broadcast: BroadcastFn) -> None:
        self.broadcast = broadcast
        self.cpu_sem = asyncio.Semaphore(2)
        self.gpu_sem = asyncio.Semaphore(1)
        self.active_jobs: dict[str, dict[str, Any]] = {}
        self.processes: dict[str, asyncio.subprocess.Process] = {}
        self.in_flight: dict[tuple[str, str, str, str], str] = {}

    def get_active_jobs_list(self) -> list[dict[str, Any]]:
        return [
            j for j in self.active_jobs.values()
            if j.get("status") in ("queued", "running")
        ]

    def is_asset_busy(self, sha256: str) -> bool:
        return any(
            j.get("sha256") == sha256 and j.get("status") in ("queued", "running")
            for j in self.active_jobs.values()
        )

    @staticmethod
    def hash_params(params: dict[str, Any]) -> str:
        raw = json.dumps(params, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    async def run_xray(self, sha256: str, force: bool = False) -> dict[str, Any]:
        engine_id = "xray_librosa_010"
        params: dict[str, Any] = {"version": "1"}
        params_hash = self.hash_params(params)

        if not force:
            cached = await database.get_analysis(sha256, "xray", engine_id, params_hash)
            if cached:
                metrics_file = BASE_DIR / cached["artifact_path"] / "xray_metrics.json"
                if metrics_file.exists():
                    return {"job_id": None, "cached": True, "analysis": cached}

        return await self._enqueue(
            sha256=sha256,
            task_type="xray",
            engine_id=engine_id,
            worker_script="w_xray.py",
            params=params,
            use_gpu=False,
        )

    async def run_stems(
        self, sha256: str, engine_id: str = "stems_demucs_v4", force: bool = False
    ) -> dict[str, Any]:
        if engine_id not in ("stems_demucs_v4", "stems_roformer_gpu"):
            raise ValueError(f"Unsupported stems engine: {engine_id}")
        params: dict[str, Any] = {"engine_id": engine_id, "segment": 7, "shifts": 1}
        params_hash = self.hash_params(params)

        if not force:
            cached = await database.get_analysis(sha256, "stems", engine_id, params_hash)
            if cached and (BASE_DIR / cached["artifact_path"] / "result.json").exists():
                return {"job_id": None, "cached": True, "analysis": cached}

        return await self._enqueue(
            sha256=sha256,
            task_type="stems",
            engine_id=engine_id,
            worker_script="w_stems.py",
            params=params,
            use_gpu=True,  # Strictly serialized via GPU Semaphore(1) for 4GB VRAM!
        )

    async def run_midi(
        self,
        sha256: str,
        *,
        stem_engine: str | None = None,
        stem_name: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        engine_id = "midi_basic_pitch"
        params: dict[str, Any] = {"stem_engine": stem_engine or "", "stem_name": stem_name or "full_mix"}
        params_hash = self.hash_params(params)

        if not force:
            cached = await database.get_analysis(sha256, "midi", engine_id, params_hash)
            if cached and (BASE_DIR / cached["artifact_path"] / "notes.json").exists():
                return {"job_id": None, "cached": True, "analysis": cached}

        override_input: Path | None = None
        if stem_engine and stem_name and stem_name != "full_mix":
            if not re.fullmatch(r"[A-Za-z0-9_\-]{1,48}", stem_engine) or not re.fullmatch(r"[A-Za-z0-9_\-]{1,48}", stem_name):
                raise ValueError("Invalid stem_engine or stem_name")
            cand = (CACHE_DIR / sha256 / f"stems_{stem_engine}" / f"{stem_name}.wav").resolve()
            if CACHE_DIR.resolve() not in cand.parents or not cand.exists():
                raise ValueError(f"Stem file not found: {stem_name}.wav ({stem_engine})")
            override_input = cand

        return await self._enqueue(
            sha256=sha256,
            task_type="midi",
            engine_id=engine_id,
            worker_script="w_midi.py",
            params=params,
            use_gpu=False,
            override_input=override_input,
        )

    async def _enqueue(
        self,
        *,
        sha256: str,
        task_type: str,
        engine_id: str,
        worker_script: str,
        params: dict[str, Any],
        use_gpu: bool,
        override_input: Path | None = None,
    ) -> dict[str, Any]:
        asset = await database.get_asset(sha256)
        if not asset:
            raise ValueError(f"Asset {sha256} not found")

        venv_python = BASE_DIR / "engines" / engine_id / "Scripts" / "python.exe"
        if not venv_python.exists():
            raise RuntimeError(f"Engine '{engine_id}' is not installed. Install it in Settings -> Engines.")

        params_hash = self.hash_params(params)
        dedup_key = (sha256, task_type, engine_id, params_hash)
        existing_id = self.in_flight.get(dedup_key)
        if existing_id and self.active_jobs.get(existing_id, {}).get("status") in ("queued", "running"):
            return {"job_id": existing_id, "cached": False, "already_running": True}

        job_id = uuid.uuid4().hex[:12]
        self.in_flight[dedup_key] = job_id
        job_info = {
            "job_id": job_id,
            "sha256": sha256,
            "task_type": task_type,
            "engine_id": engine_id,
            "status": "queued",
            "progress": 0,
            "stage": "Queued...",
        }
        self.active_jobs[job_id] = job_info
        await self.broadcast("job_progress", job_info)

        asyncio.create_task(
            self._execute_job(
                job_id=job_id,
                asset=asset,
                task_type=task_type,
                engine_id=engine_id,
                worker_script=worker_script,
                venv_python=venv_python,
                params=params,
                params_hash=params_hash,
                use_gpu=use_gpu,
                override_input=override_input,
                dedup_key=dedup_key,
            )
        )
        return {"job_id": job_id, "cached": False, "already_running": False}

    async def _execute_job(
        self,
        *,
        job_id: str,
        asset: dict[str, Any],
        task_type: str,
        engine_id: str,
        worker_script: str,
        venv_python: Path,
        params: dict[str, Any],
        params_hash: str,
        use_gpu: bool,
        override_input: Path | None = None,
        dedup_key: tuple[str, str, str, str] | None = None,
    ) -> None:
        sem = self.gpu_sem if use_gpu else self.cpu_sem
        sha256 = asset["sha256"]
        suffix = f"_{params.get('stem_name')}" if task_type == "midi" and params.get("stem_name") else ""
        out_dir = CACHE_DIR / sha256 / f"{task_type}_{engine_id}{suffix}"
        out_dir.mkdir(parents=True, exist_ok=True)
        params_file = out_dir / "_params.json"
        params_file.write_text(json.dumps(params, ensure_ascii=False), encoding="utf-8")

        input_path = override_input if override_input is not None else (BASE_DIR / asset["file_path"])
        script_path = WORKERS_DIR / worker_script
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        bin_dir = BASE_DIR / "bin"
        if bin_dir.exists():
            env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")

        async with sem:
            t_start = time.perf_counter()
            self.active_jobs[job_id]["status"] = "running"
            await self.broadcast("job_progress", self.active_jobs[job_id])

            cmd = [
                str(venv_python),
                str(script_path),
                "--input",
                str(input_path),
                "--output-dir",
                str(out_dir),
                "--params",
                str(params_file),
            ]
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                    creationflags=CREATE_NO_WINDOW,
                )
                self.processes[job_id] = proc

                assert proc.stdout is not None
                stderr_task = asyncio.create_task(proc.stderr.read()) if proc.stderr else None
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    try:
                        msg = json.loads(text)
                        if "progress" in msg:
                            self.active_jobs[job_id]["progress"] = msg["progress"]
                            self.active_jobs[job_id]["stage"] = msg.get("stage", "")
                            await self.broadcast("job_progress", self.active_jobs[job_id])
                    except json.JSONDecodeError:
                        pass

                stderr_bytes = (await stderr_task) if stderr_task else b""
                rc = await proc.wait()
                self.processes.pop(job_id, None)
                elapsed_ms = int((time.perf_counter() - t_start) * 1000)

                if rc != 0:
                    err_text = stderr_bytes.decode("utf-8", errors="replace").strip()[-800:]
                    await database.record_worker_run(
                        engine_id=engine_id,
                        task_type=task_type,
                        asset_sha256=sha256,
                        duration_ms=elapsed_ms,
                        status="error",
                    )
                    self.active_jobs[job_id]["status"] = "error"
                    self.active_jobs[job_id]["error"] = err_text or f"Worker exited with code {rc}"
                    await self.broadcast("job_error", self.active_jobs[job_id])
                    return

                result_path = out_dir / "result.json"
                summary: dict[str, Any] = {}
                if result_path.exists():
                    summary = json.loads(result_path.read_text(encoding="utf-8")).get("summary", {})

                rel_artifact = str(out_dir.relative_to(BASE_DIR)).replace("\\", "/")
                await database.upsert_analysis(
                    asset_sha256=sha256,
                    task_type=task_type,
                    engine_id=engine_id,
                    params_hash=params_hash,
                    artifact_path=rel_artifact,
                    summary=summary,
                )
                await database.record_worker_run(
                    engine_id=engine_id,
                    task_type=task_type,
                    asset_sha256=sha256,
                    duration_ms=elapsed_ms,
                    status="done",
                )

                self.active_jobs[job_id]["status"] = "done"
                self.active_jobs[job_id]["progress"] = 100
                self.active_jobs[job_id]["duration_ms"] = elapsed_ms
                self.active_jobs[job_id]["summary"] = summary
                await self.broadcast("job_done", self.active_jobs[job_id])
            except Exception as exc:
                self.processes.pop(job_id, None)
                self.active_jobs[job_id]["status"] = "error"
                self.active_jobs[job_id]["error"] = str(exc)
                await self.broadcast("job_error", self.active_jobs[job_id])
            finally:
                if dedup_key and self.in_flight.get(dedup_key) == job_id:
                    self.in_flight.pop(dedup_key, None)

    async def run_master(
        self,
        sha256: str,
        recipe: dict[str, Any],
        label: str = "Master",
        reference_sha256: str | None = None,
    ) -> dict[str, Any]:
        engine_id = "master_pedalboard_v1"
        asset = await database.get_asset(sha256)
        if not asset:
            raise ValueError(f"Asset {sha256} not found")
        venv_python = BASE_DIR / "engines" / engine_id / "Scripts" / "python.exe"
        if not venv_python.exists():
            raise RuntimeError(f"Engine '{engine_id}' is not installed")

        params = json.loads(json.dumps(recipe))
        if reference_sha256:
            ref_asset = await database.get_asset(reference_sha256)
            if ref_asset:
                params.setdefault("reference", {})["reference_path"] = str(
                    (BASE_DIR / ref_asset["file_path"]).resolve()
                )

        job_id = uuid.uuid4().hex[:12]
        job_info = {
            "job_id": job_id,
            "sha256": sha256,
            "task_type": "master",
            "engine_id": engine_id,
            "status": "queued",
            "progress": 0,
            "stage": "Queued for mastering...",
        }
        self.active_jobs[job_id] = job_info
        await self.broadcast("job_progress", job_info)

        asyncio.create_task(
            self._execute_master_job(
                job_id=job_id,
                asset=asset,
                engine_id=engine_id,
                venv_python=venv_python,
                params=params,
                label=label,
            )
        )
        return {"job_id": job_id}

    async def _execute_master_job(
        self,
        *,
        job_id: str,
        asset: dict[str, Any],
        engine_id: str,
        venv_python: Path,
        params: dict[str, Any],
        label: str,
    ) -> None:
        sha256 = asset["sha256"]
        tmp_dir = CACHE_DIR / "_master_tmp" / job_id
        tmp_dir.mkdir(parents=True, exist_ok=True)
        params_file = tmp_dir / "recipe.json"
        params_file.write_text(json.dumps(params, indent=2, ensure_ascii=False), encoding="utf-8")

        input_path = BASE_DIR / asset["file_path"]
        script_path = WORKERS_DIR / "w_master.py"
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        bin_dir = BASE_DIR / "bin"
        if bin_dir.exists():
            env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")

        async with self.cpu_sem:
            t_start = time.perf_counter()
            self.active_jobs[job_id]["status"] = "running"
            await self.broadcast("job_progress", self.active_jobs[job_id])

            cmd = [
                str(venv_python),
                str(script_path),
                "--input",
                str(input_path),
                "--output-dir",
                str(tmp_dir),
                "--params",
                str(params_file),
            ]
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                    creationflags=CREATE_NO_WINDOW,
                )
                self.processes[job_id] = proc
                assert proc.stdout is not None
                stderr_task = asyncio.create_task(proc.stderr.read()) if proc.stderr else None
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if not text:
                        continue
                    try:
                        msg = json.loads(text)
                        if "progress" in msg:
                            self.active_jobs[job_id]["progress"] = msg["progress"]
                            self.active_jobs[job_id]["stage"] = msg.get("stage", "")
                            await self.broadcast("job_progress", self.active_jobs[job_id])
                    except json.JSONDecodeError:
                        pass

                stderr_bytes = (await stderr_task) if stderr_task else b""
                rc = await proc.wait()
                self.processes.pop(job_id, None)
                elapsed_ms = int((time.perf_counter() - t_start) * 1000)

                if rc != 0:
                    err_text = stderr_bytes.decode("utf-8", errors="replace").strip()[-800:]
                    await database.record_worker_run(
                        engine_id=engine_id,
                        task_type="master",
                        asset_sha256=sha256,
                        duration_ms=elapsed_ms,
                        status="error",
                    )
                    self.active_jobs[job_id]["status"] = "error"
                    self.active_jobs[job_id]["error"] = err_text or f"w_master exited with {rc}"
                    await self.broadcast("job_error", self.active_jobs[job_id])
                    return

                res_data = json.loads((tmp_dir / "result.json").read_text(encoding="utf-8"))
                summary = res_data.get("summary", {})
                out_wav = tmp_dir / "master_out.wav"

                # Hash rendered file and move into renders/<short_sha256>.wav
                h = hashlib.sha256()
                with out_wav.open("rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(chunk)
                render_sha = h.hexdigest()

                RENDERS_DIR.mkdir(parents=True, exist_ok=True)
                dest_wav = RENDERS_DIR / f"{render_sha[:16]}.wav"
                shutil.move(str(out_wav), str(dest_wav))

                parent_tags = dict((asset.get("metadata") or {}).get("tags") or {})
                render_display_name = f"{asset['display_name']} [{label}]"
                inherited_tags = {**parent_tags, "title": render_display_name}

                render_asset = await database.upsert_asset(
                    sha256=render_sha,
                    parent_sha256=sha256,
                    project_group=asset.get("project_group") or asset["display_name"],
                    display_name=render_display_name,
                    file_path=str(dest_wav.relative_to(BASE_DIR)).replace("\\", "/"),
                    duration_sec=float(summary.get("duration_sec", asset["duration_sec"])),
                    sample_rate=int(summary.get("sample_rate", asset["sample_rate"])),
                    channels=2,
                    metadata={
                        "original_filename": dest_wav.name,
                        "size_bytes": dest_wav.stat().st_size,
                        "codec": f"pcm_s{summary.get('bit_depth', 24)}le",
                        "bit_depth": str(summary.get("bit_depth", 24)),
                        "tags": inherited_tags,
                        "master_summary": summary,
                    },
                    recipe=params,
                    lyrics_text=asset.get("lyrics_text", ""),
                )

                await database.record_worker_run(
                    engine_id=engine_id,
                    task_type="master",
                    asset_sha256=render_sha,
                    duration_ms=elapsed_ms,
                    status="done",
                )

                self.active_jobs[job_id]["status"] = "done"
                self.active_jobs[job_id]["progress"] = 100
                self.active_jobs[job_id]["render_sha256"] = render_sha
                self.active_jobs[job_id]["summary"] = summary
                await self.broadcast(
                    "master_done",
                    {
                        "job_id": job_id,
                        "parent_sha256": sha256,
                        "render_sha256": render_sha,
                        "display_name": render_asset["display_name"],
                        "summary": summary,
                        "duration_ms": elapsed_ms,
                    },
                )
                # Auto-trigger X-Ray on the new render so Split Spectrogram & exact LUFS appear automatically
                try:
                    await self.run_xray(render_sha)
                except Exception:
                    pass
            except Exception as exc:
                self.processes.pop(job_id, None)
                self.active_jobs[job_id]["status"] = "error"
                self.active_jobs[job_id]["error"] = str(exc)
                await self.broadcast("job_error", self.active_jobs[job_id])
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    async def cancel_job(self, job_id: str) -> bool:
        proc = self.processes.get(job_id)
        if not proc:
            return False
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            proc.kill()
        if job_id in self.active_jobs:
            self.active_jobs[job_id]["status"] = "cancelled"
            await self.broadcast("job_error", self.active_jobs[job_id])
        return True
