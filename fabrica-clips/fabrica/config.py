"""Configuración: valores por defecto + config.json editable desde el panel."""
from __future__ import annotations

import copy
import json
import os
import secrets
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("FABRICA_CONFIG", APP_DIR / "config.json"))

DEFAULTS: dict = {
    # Carpeta donde OBS guarda los replays. Vacío = preguntarle a OBS (o ~/Movies).
    "watch_dir": "",
    "output_dir": "~/Movies/FabricaClips",
    # OBS nombra los replays "Replay 2026-11-19 00-12-33.mkv".
    "replay_prefix": "Replay",
    "language": "es",
    "whisper_model": "small",
    # Pista de audio (1 = primera) que solo lleva tu micrófono. Si el archivo no
    # tiene tantas pistas se transcribe la mezcla completa.
    "mic_track": 2,
    "captions": True,
    # 1.0 = se ve todo el ancho del juego; valores mayores recortan los lados.
    "zoom": 1.5,
    "hashtags": "#gta6 #gtavi #gta6español #gaming",
    "obs": {"host": "127.0.0.1", "port": 4455, "password": ""},
    "autoclip": {
        "enabled": False,
        "input": "",  # nombre de la fuente de micrófono en OBS
        "threshold_db": -8.0,
        "hold_ms": 300,
        "delay_s": 5,
        "cooldown_s": 40,
    },
    "panel": {"port": 8765, "token": ""},
}

# Claves que el panel puede cambiar (el resto solo a mano en config.json).
EDITABLE = {
    "watch_dir": str,
    "replay_prefix": str,
    "language": str,
    "whisper_model": str,
    "mic_track": int,
    "captions": bool,
    "zoom": float,
    "hashtags": str,
    "obs": {"host": str, "port": int, "password": str},
    "autoclip": {
        "enabled": bool,
        "input": str,
        "threshold_db": float,
        "hold_ms": int,
        "delay_s": float,
        "cooldown_s": float,
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _coerce(kind, value):
    if kind is bool:
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "si", "sí", "on")
        return bool(value)
    return kind(value)


class Config:
    """Acceso seguro entre hilos a la configuración."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else CONFIG_PATH
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with self._lock:
            stored = {}
            if self.path.exists():
                try:
                    stored = json.loads(self.path.read_text("utf-8"))
                except (OSError, ValueError):
                    stored = {}
            self.data = _merge(DEFAULTS, stored)
            if not self.data["panel"].get("token"):
                self.data["panel"]["token"] = secrets.token_urlsafe(9)
                self.save()

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.path)

    def get(self, *keys, default=None):
        with self._lock:
            node = self.data
            for key in keys:
                if not isinstance(node, dict) or key not in node:
                    return default
                node = node[key]
            return copy.deepcopy(node)

    def update(self, changes: dict) -> None:
        """Aplica solo las claves permitidas, convirtiendo tipos."""
        with self._lock:
            self._apply(self.data, changes or {}, EDITABLE)
            self.data["zoom"] = max(1.0, min(4.0, float(self.data["zoom"])))
            self.save()

    def _apply(self, target: dict, changes: dict, schema: dict) -> None:
        for key, kind in schema.items():
            if key not in changes:
                continue
            value = changes[key]
            if isinstance(kind, dict):
                if isinstance(value, dict):
                    self._apply(target.setdefault(key, {}), value, kind)
                continue
            try:
                target[key] = _coerce(kind, value)
            except (TypeError, ValueError):
                continue

    def output_dir(self) -> Path:
        path = Path(os.path.expanduser(self.get("output_dir"))).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def public(self) -> dict:
        """Configuración para el panel, sin secretos."""
        data = self.get()
        data["obs"]["password"] = "••••" if data["obs"].get("password") else ""
        data["panel"].pop("token", None)
        return data
