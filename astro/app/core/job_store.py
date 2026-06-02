import json
import os
import time
import uuid
import logging
import threading
from pathlib import Path
from typing import Any, Optional

from app.models.enums import JobStatus

logger = logging.getLogger(__name__)

# Directory where each job is persisted as {job_id}.json, alongside a
# jobs.json registry listing every known id (used for collision checks).
JOBS_DIR = Path(os.getenv("ASTRO_JOBS_DIR", ".__jobs"))
JOB_ID_LENGTH = 8


def _status_value(status: Any) -> Any:
    return getattr(status, "value", status)


class JobStore:
    def __init__(self, jobs_dir: Path = JOBS_DIR):
        self.jobs_dir = Path(jobs_dir)
        self.registry_file = self.jobs_dir / "jobs.json"
        self._lock = threading.RLock()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        if not self.registry_file.exists():
            self._write_registry([])

    # --- Paths & atomic file helpers ---

    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def _atomic_write(self, path: Path, payload: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, default=str)
        os.replace(tmp, path)

    def _read_registry(self) -> list:
        try:
            with open(self.registry_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _write_registry(self, ids: list) -> None:
        self._atomic_write(self.registry_file, ids)

    def _read_job(self, job_id: str) -> Optional[dict]:
        try:
            with open(self._job_path(job_id), "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _write_job(self, job_id: str, data: dict) -> None:
        self._atomic_write(self._job_path(job_id), data)

    # --- Public API ---

    def create(self) -> str:
        """Reserve a unique 8-char job id, persist its initial record, and
        register it. The registry guarantees ids never clash."""
        with self._lock:
            ids = self._read_registry()
            existing = set(ids)
            job_id = uuid.uuid4().hex[:JOB_ID_LENGTH]
            while job_id in existing:
                job_id = uuid.uuid4().hex[:JOB_ID_LENGTH]

            ids.append(job_id)
            self._write_registry(ids)
            self._write_job(job_id, {
                "job_id": job_id,
                "status": _status_value(JobStatus.QUEUED),
                "created_at": int(time.time()),
                "result": None,
                "error": None,
                "error_code": None,
            })
            return job_id

    def set_status(self, job_id: str, status: JobStatus) -> None:
        with self._lock:
            data = self._read_job(job_id)
            if data is not None:
                data["status"] = _status_value(status)
                self._write_job(job_id, data)

    def set_result(self, job_id: str, result: dict) -> None:
        with self._lock:
            data = self._read_job(job_id)
            if data is None:
                return
            data["status"] = _status_value(JobStatus.COMPLETED)
            data["result"] = result
            data["completed_at"] = int(time.time())
            created_at = data.get("created_at", 0)
            if created_at:
                data["duration_seconds"] = data["completed_at"] - created_at
            self._write_job(job_id, data)

    def set_failed(self, job_id: str, error: str, code: str) -> None:
        with self._lock:
            data = self._read_job(job_id)
            if data is None:
                return
            data["status"] = _status_value(JobStatus.FAILED)
            data["error"] = error
            data["error_code"] = code
            data["completed_at"] = int(time.time())
            self._write_job(job_id, data)

    def get(self, job_id: str) -> Optional[dict]:
        with self._lock:
            return self._read_job(job_id)

    def list_ids(self) -> list:
        with self._lock:
            return self._read_registry()

    def cleanup_expired(self, max_age_hours: int = 24) -> int:
        current_time = int(time.time())
        max_age_seconds = max_age_hours * 3600
        removed = 0
        with self._lock:
            ids = self._read_registry()
            surviving = []
            for job_id in ids:
                data = self._read_job(job_id)
                created_at = data.get("created_at", current_time) if data else current_time
                if current_time - created_at > max_age_seconds:
                    try:
                        self._job_path(job_id).unlink(missing_ok=True)
                    except OSError as e:
                        logger.warning("Failed to delete expired job %s: %s", job_id, e)
                    removed += 1
                else:
                    surviving.append(job_id)
            if removed:
                self._write_registry(surviving)
        return removed


job_store_instance = JobStore()
