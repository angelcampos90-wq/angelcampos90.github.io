"""Cola de procesamiento: replay de OBS → clip vertical con subtítulos."""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import threading
import traceback
import unicodedata
from pathlib import Path

from . import captions, media, render
from .config import Config
from .store import ClipStore
from .transcribe import Transcriber, Word


def slugify(text: str, fallback: str = "clip") -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", plain).strip("-").lower()
    return slug[:60] or fallback


class Worker:
    def __init__(self, config: Config, store: ClipStore, transcriber=None):
        self.config = config
        self.store = store
        self._transcriber = transcriber
        self._queue: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._enqueue_lock = threading.Lock()

    # ---- rutas -----------------------------------------------------------
    def clips_dir(self) -> Path:
        path = self.config.output_dir() / "clips"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def work_dir(self, clip_id: str) -> Path:
        path = self.config.output_dir() / "work" / clip_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def video_path(self, clip_id: str) -> Path:
        return self.clips_dir() / f"{clip_id}.mp4"

    def thumb_path(self, clip_id: str) -> Path:
        return self.clips_dir() / f"{clip_id}.jpg"

    # ---- cola ------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        for clip_id in self.store.pending_ids():
            self._queue.put(clip_id)
        self._thread = threading.Thread(target=self._loop, name="worker", daemon=True)
        self._thread.start()

    def enqueue_source(self, path: str) -> dict | None:
        """Encola un archivo nuevo. Devuelve None si ya estaba registrado."""
        path = os.path.abspath(os.path.expanduser(str(path)))
        with self._enqueue_lock:
            if self.store.has_source(path):
                return None
            clip = self.store.create(path, zoom=float(self.config.get("zoom")))
        self._queue.put(clip["id"])
        return clip

    def rerender(self, clip_id: str, zoom=None, start=None, end=None) -> dict | None:
        clip = self.store.get(clip_id)
        if not clip or clip["status"] in ("queued", "processing"):
            return None
        fields: dict = {"status": "queued", "stage": "", "error": "", "approved_path": ""}
        if clip.get("approved_path"):
            Path(clip["approved_path"]).unlink(missing_ok=True)
        if zoom is not None:
            fields["zoom"] = float(zoom)
        if start is not None:
            fields["start"] = float(start)
        if end is not None:
            fields["end"] = float(end)
        clip = self.store.update(clip_id, **fields)
        self._queue.put(clip_id)
        return clip

    def _loop(self) -> None:
        while True:
            clip_id = self._queue.get()
            try:
                self.process(clip_id)
            except Exception as exc:  # el hilo nunca debe morir
                traceback.print_exc()
                self.store.update(clip_id, status="error", stage="", error=str(exc)[:500])

    # ---- proceso ---------------------------------------------------------
    def transcriber(self) -> Transcriber:
        if self._transcriber is None:
            self._transcriber = Transcriber(
                self.config.get("whisper_model"), self.config.get("language")
            )
        return self._transcriber

    def _words(self, clip: dict, info: media.MediaInfo, work: Path) -> tuple[list[Word], str]:
        """Palabras con tiempos; se guardan para no volver a transcribir."""
        cache = work / "words.json"
        if cache.exists():
            try:
                return [Word(**w) for w in json.loads(cache.read_text("utf-8"))], ""
            except (ValueError, TypeError):
                pass
        if not self.config.get("captions") or info.audio_streams == 0:
            return [], ""
        self.store.update(clip["id"], stage="Transcribiendo tu voz…")
        mic_track = int(self.config.get("mic_track") or 1)
        stream = mic_track - 1 if info.audio_streams >= mic_track else 0
        wav = work / "voz.wav"
        try:
            media.extract_audio(clip["source"], str(wav), stream)
            words = self.transcriber().transcribe(str(wav))
        except Exception as exc:
            traceback.print_exc()
            return [], f"Sin subtítulos: {str(exc)[:200]}"
        finally:
            wav.unlink(missing_ok=True)
        cache.write_text(json.dumps([w.to_dict() for w in words], ensure_ascii=False), "utf-8")
        return words, ""

    def process(self, clip_id: str) -> dict | None:
        clip = self.store.get(clip_id)
        if not clip or clip["status"] != "queued":
            return clip
        if not os.path.exists(clip["source"]):
            return self.store.update(
                clip_id, status="error", error="No encuentro el archivo original."
            )
        self.store.update(clip_id, status="processing", stage="Leyendo el video…")
        info = media.probe(clip["source"])
        work = self.work_dir(clip_id)
        words, warning = self._words(clip, info, work)

        start = max(0.0, float(clip.get("start") or 0.0))
        end = float(clip.get("end") or 0.0)
        if end <= start or end > info.duration:
            end = info.duration
        if end - start < 0.5:
            start, end = 0.0, info.duration

        cards = captions.group_words(words)
        shutil.rmtree(work / "caps", ignore_errors=True)
        listing = None
        if cards:
            listing = captions.write_overlay(cards, start, end, str(work / "caps"))

        self.store.update(clip_id, stage="Creando el clip vertical…")
        output = self.video_path(clip_id)
        partial = output.with_suffix(".partial.mp4")
        render.render_vertical(
            clip["source"], str(partial), info,
            zoom=float(clip.get("zoom") or self.config.get("zoom")),
            start=start, end=end, captions_list=listing,
        )
        os.replace(partial, output)
        try:
            media.thumbnail(str(output), str(self.thumb_path(clip_id)), (end - start) * 0.3)
        except media.MediaError:
            pass

        text = " ".join(w.text for w in words if start <= w.start < end)
        fields = dict(
            status="ready", stage="", error="", warning=warning,
            duration=round(end - start, 2), source_duration=round(info.duration, 2),
            start=round(start, 2), end=round(end, 2),
            text=text, has_captions=bool(listing),
        )
        if not clip.get("title") and text:
            fields["title"] = text[:70].strip()
        return self.store.update(clip_id, **fields)

    # ---- acciones del panel ---------------------------------------------
    def approve(self, clip_id: str) -> dict | None:
        clip = self.store.get(clip_id)
        if not clip or clip["status"] not in ("ready", "approved"):
            return None
        folder = self.config.output_dir() / "aprobados"
        folder.mkdir(parents=True, exist_ok=True)
        if clip.get("approved_path"):
            Path(clip["approved_path"]).unlink(missing_ok=True)
        target = folder / f"{slugify(clip.get('title') or '')}-{clip_id[-11:]}.mp4"
        shutil.copy2(self.video_path(clip_id), target)
        return self.store.update(clip_id, status="approved", approved_path=str(target))

    def discard(self, clip_id: str) -> dict | None:
        clip = self.store.get(clip_id)
        if not clip:
            return None
        if clip.get("approved_path"):
            Path(clip["approved_path"]).unlink(missing_ok=True)
        return self.store.update(clip_id, status="discarded", approved_path="")

    def restore(self, clip_id: str) -> dict | None:
        clip = self.store.get(clip_id)
        if not clip or clip["status"] not in ("approved", "discarded", "error"):
            return None
        if clip["status"] == "error" or not self.video_path(clip_id).exists():
            self.store.update(clip_id, status="queued", stage="", error="")
            self._queue.put(clip_id)
            return self.store.get(clip_id)
        if clip.get("approved_path"):
            Path(clip["approved_path"]).unlink(missing_ok=True)
        return self.store.update(clip_id, status="ready", approved_path="")
