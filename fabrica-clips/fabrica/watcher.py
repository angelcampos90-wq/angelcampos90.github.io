"""Vigila la carpeta de OBS y encola los replays nuevos.

Funciona aunque OBS no esté conectado por WebSocket: basta con pulsar el
atajo «Guardar repetición» dentro de OBS.
"""
from __future__ import annotations

import os
import threading
import time

VIDEO_EXTENSIONS = (".mkv", ".mp4", ".mov", ".flv", ".ts", ".m4v")


class Watcher:
    def __init__(self, get_dir, prefix_getter, on_file, interval: float = 1.0):
        self.get_dir = get_dir
        self.prefix_getter = prefix_getter
        self.on_file = on_file
        self.interval = interval
        self.started = time.time()
        self._sizes: dict[str, tuple[int, int]] = {}  # ruta → (tamaño, lecturas iguales)
        self._done: set[str] = set()
        self._extra: set[str] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def add(self, path: str) -> None:
        """Archivo avisado por OBS: se procesa aunque esté en otra carpeta."""
        with self._lock:
            self._extra.add(os.path.abspath(path))

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.scan()
            except Exception:
                pass
            self._stop.wait(self.interval)

    def _candidates(self) -> list[str]:
        with self._lock:
            paths = set(self._extra)
        folder = self.get_dir()
        if folder and os.path.isdir(folder):
            prefix = (self.prefix_getter() or "").lower()
            for entry in os.scandir(folder):
                name = entry.name.lower()
                if not entry.is_file() or not name.endswith(VIDEO_EXTENSIONS):
                    continue
                if prefix and not name.startswith(prefix):
                    continue
                path = os.path.abspath(entry.path)
                if path in self._done or path in paths:
                    continue
                if entry.stat().st_mtime < self.started - 5:  # replays viejos
                    self._done.add(path)
                    continue
                paths.add(path)
        return sorted(paths)

    def scan(self) -> list[str]:
        """Una pasada. Devuelve los archivos que ya terminaron de escribirse."""
        ready = []
        for path in self._candidates():
            if path in self._done:
                with self._lock:
                    self._extra.discard(path)
                continue
            try:
                current = os.path.getsize(path)
            except OSError:
                continue
            size, stable = self._sizes.get(path, (-1, 0))
            stable = stable + 1 if (current == size and current > 0) else 0
            self._sizes[path] = (current, stable)
            if stable >= 2:  # dos lecturas seguidas sin crecer = archivo completo
                self._done.add(path)
                self._sizes.pop(path, None)
                with self._lock:
                    self._extra.discard(path)
                ready.append(path)
        for path in ready:
            self.on_file(path)
        return ready
