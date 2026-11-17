"""Utilidades compartidas: video de prueba, transcriptor falso y app temporal."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fabrica.config import Config  # noqa: E402
from fabrica.transcribe import Word  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg no está instalado",
)

WORDS = [
    Word(0.50, 0.90, "¡No"), Word(0.90, 1.20, "puede"), Word(1.20, 1.70, "ser!"),
    Word(2.40, 2.80, "Mira"), Word(2.80, 3.10, "ese"), Word(3.10, 3.60, "carro,"),
    Word(3.60, 3.90, "va"), Word(3.90, 4.50, "volando."),
]


class FakeTranscriber:
    """Devuelve siempre las mismas palabras (sin modelo ni internet)."""

    def __init__(self, words=WORDS):
        self.words = list(words)
        self.calls = 0

    def transcribe(self, wav_path):
        self.calls += 1
        return list(self.words)


def make_video(path: Path, seconds: float = 6.0, audio_tracks: int = 2) -> Path:
    """Video 1080p60 parecido a un replay de OBS (pista 1 mezcla, pista 2 micrófono)."""
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=60"]
    for index in range(audio_tracks):
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={300 + 200 * index}:sample_rate=48000"]
    cmd += ["-map", "0:v"]
    for index in range(audio_tracks):
        cmd += ["-map", f"{index + 1}:a"]
    cmd += ["-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30",
            "-pix_fmt", "yuv420p"]
    if audio_tracks:
        cmd += ["-c:a", "aac", "-b:a", "64k"]
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


@pytest.fixture(scope="session")
def sample_replay(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("muestra")
    return make_video(folder / "muestra.mkv")


@pytest.fixture
def config(tmp_path) -> Config:
    watch = tmp_path / "obs"
    watch.mkdir()
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "output_dir": str(tmp_path / "salida"),
        "watch_dir": str(watch),
        "obs": {"host": "127.0.0.1", "port": 1, "password": ""},
    }))
    return Config(path)


def probe_video(path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
         "-show_format", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {
        "width": video["width"], "height": video["height"],
        "sar": video.get("sample_aspect_ratio", "1:1"),
        "audio": sum(1 for s in data["streams"] if s["codec_type"] == "audio"),
        "duration": float(data["format"]["duration"]),
    }


def wait_for(condition, timeout: float = 30.0, step: float = 0.1):
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(step)
    raise AssertionError("La condición no se cumplió a tiempo.")
