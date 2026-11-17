"""Registro de clips guardado en disco (clips.json)."""
from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

# queued → processing → ready → approved / discarded (o error)
STATUSES = ("queued", "processing", "ready", "approved", "discarded", "error")


class ClipStore:
    def __init__(self, output_dir: Path):
        self.dir = Path(output_dir)
        self.path = self.dir / "clips.json"
        self._lock = threading.RLock()
        self._clips: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            items = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        for clip in items:
            # Lo que quedó a medias al cerrar la app se vuelve a encolar.
            if clip.get("status") == "processing":
                clip["status"] = "queued"
            self._clips[clip["id"]] = clip

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(list(self._clips.values()), indent=1, ensure_ascii=False), "utf-8"
        )
        os.replace(tmp, self.path)

    def create(self, source: str, **fields) -> dict:
        with self._lock:
            now = time.time()
            clip_id = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-" + uuid.uuid4().hex[:4]
            clip = {
                "id": clip_id,
                "source": str(source),
                "created": now,
                "version": 1,
                "status": "queued",
                "stage": "",
                "error": "",
                "warning": "",
                "title": "",
                "text": "",
                "duration": 0.0,
                "source_duration": 0.0,
                "start": 0.0,
                "end": 0.0,
                "zoom": 1.5,
                "has_captions": False,
                "approved_path": "",
            }
            clip.update(fields)
            self._clips[clip_id] = clip
            self._save()
            return copy.deepcopy(clip)

    def update(self, clip_id: str, **fields) -> dict | None:
        with self._lock:
            clip = self._clips.get(clip_id)
            if clip is None:
                return None
            clip.update(fields)
            clip["version"] = clip.get("version", 0) + 1
            self._save()
            return copy.deepcopy(clip)

    def remove(self, clip_id: str) -> None:
        with self._lock:
            if self._clips.pop(clip_id, None) is not None:
                self._save()

    def get(self, clip_id: str) -> dict | None:
        with self._lock:
            clip = self._clips.get(clip_id)
            return copy.deepcopy(clip) if clip else None

    def all(self) -> list[dict]:
        with self._lock:
            return sorted(
                (copy.deepcopy(c) for c in self._clips.values()),
                key=lambda c: c["created"],
                reverse=True,
            )

    def has_source(self, source: str) -> bool:
        with self._lock:
            return any(c["source"] == str(source) for c in self._clips.values())

    def pending_ids(self) -> list[str]:
        with self._lock:
            queued = [c for c in self._clips.values() if c["status"] == "queued"]
            return [c["id"] for c in sorted(queued, key=lambda c: c["created"])]
