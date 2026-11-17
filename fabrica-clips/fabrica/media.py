"""Utilidades de ffmpeg/ffprobe."""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
from dataclasses import dataclass

_EXTRA_PATHS = ("/opt/homebrew/bin", "/usr/local/bin")


class MediaError(RuntimeError):
    pass


@functools.lru_cache(maxsize=None)
def tool(name: str) -> str:
    """Ruta de ffmpeg/ffprobe (incluye las carpetas de Homebrew en macOS)."""
    found = shutil.which(name)
    if found:
        return found
    for folder in _EXTRA_PATHS:
        candidate = os.path.join(folder, name)
        if os.access(candidate, os.X_OK):
            return candidate
    raise MediaError(
        f"No encuentro '{name}'. Instálalo con: brew install ffmpeg"
    )


def run(cmd: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-6:])
        raise MediaError(f"{os.path.basename(cmd[0])} falló:\n{tail}")
    return proc


@dataclass
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float
    audio_streams: int


def _rate(text: str) -> float:
    try:
        num, _, den = (text or "0").partition("/")
        value = float(num) / float(den or 1)
        return value if value == value and value > 0 else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(path: str) -> MediaInfo:
    out = run(
        [
            tool("ffprobe"), "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        timeout=60,
    ).stdout
    data = json.loads(out or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise MediaError("El archivo no tiene video.")
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    return MediaInfo(
        duration=duration,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        fps=_rate(video.get("avg_frame_rate")) or _rate(video.get("r_frame_rate")) or 30.0,
        audio_streams=sum(1 for s in streams if s.get("codec_type") == "audio"),
    )


@functools.lru_cache(maxsize=None)
def encoders() -> frozenset[str]:
    out = run([tool("ffmpeg"), "-hide_banner", "-encoders"], timeout=30).stdout
    names = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            names.add(parts[1])
    return frozenset(names)


def video_encoder_options() -> list[list[str]]:
    """Codificadores a probar, del más rápido al más compatible."""
    options: list[list[str]] = []
    available = encoders()
    if "h264_videotoolbox" in available:  # chip de Apple: usa el hardware
        options.append(
            ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-maxrate", "16M",
             "-bufsize", "24M", "-profile:v", "high"]
        )
    if "libx264" in available:
        options.append(
            ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high"]
        )
    if not options:
        options.append(["-c:v", "mpeg4", "-q:v", "3"])
    return options


def extract_audio(src: str, dst: str, stream_index: int = 0) -> None:
    """Extrae una pista a WAV mono 16 kHz (lo que espera Whisper)."""
    run(
        [
            tool("ffmpeg"), "-y", "-v", "error", "-i", str(src),
            "-map", f"0:a:{stream_index}", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(dst),
        ],
        timeout=600,
    )


def thumbnail(src: str, dst: str, at: float) -> None:
    run(
        [
            tool("ffmpeg"), "-y", "-v", "error", "-ss", f"{max(0.0, at):.3f}", "-i", str(src),
            "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(dst),
        ],
        timeout=120,
    )
