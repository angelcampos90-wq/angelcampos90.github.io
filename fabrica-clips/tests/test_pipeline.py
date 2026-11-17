"""Proceso completo con ffmpeg real y un transcriptor falso."""
from __future__ import annotations

import subprocess
from pathlib import Path

from conftest import FakeTranscriber, make_video, needs_ffmpeg, probe_video

from fabrica.store import ClipStore
from fabrica.worker import Worker

pytestmark = needs_ffmpeg


def make_worker(config, transcriber=None):
    store = ClipStore(config.output_dir())
    return Worker(config, store, transcriber=transcriber or FakeTranscriber()), store


def brightest(video: Path, at: float, box: tuple[int, int, int, int]) -> int:
    """Valor más brillante dentro de una zona del fotograma."""
    from PIL import Image

    frame = video.with_suffix(f".{at}.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(video),
                    "-frames:v", "1", str(frame)], check=True)
    image = Image.open(frame).convert("L").crop(box)
    return image.getextrema()[1]


def test_replay_becomes_vertical_clip_with_captions(config, sample_replay):
    transcriber = FakeTranscriber()
    worker, store = make_worker(config, transcriber)
    clip = worker.enqueue_source(str(sample_replay))
    result = worker.process(clip["id"])

    assert result["status"] == "ready", result["error"]
    assert result["has_captions"] and result["warning"] == ""
    assert result["title"].startswith("¡No puede ser!")
    video = worker.video_path(clip["id"])
    info = probe_video(video)
    assert (info["width"], info["height"], info["sar"]) == (1080, 1920, "1:1")
    assert info["audio"] == 1
    assert abs(info["duration"] - 6.0) < 0.3
    assert worker.thumb_path(clip["id"]).exists()

    # Con subtítulo hay texto blanco bajo el juego; en silencio solo fondo oscuro.
    strip = (100, 1250, 980, 1430)
    assert brightest(video, 1.0, strip) > 230
    assert brightest(video, 5.5, strip) < 200


def test_rerender_trims_reuses_transcript_and_goes_fullscreen(config, sample_replay):
    transcriber = FakeTranscriber()
    worker, store = make_worker(config, transcriber)
    clip = worker.enqueue_source(str(sample_replay))
    worker.process(clip["id"])

    worker.rerender(clip["id"], zoom=99, start=2.0, end=5.0)
    result = worker.process(clip["id"])
    assert result["status"] == "ready"
    assert (result["start"], result["end"], result["duration"]) == (2.0, 5.0, 3.0)
    assert transcriber.calls == 1  # no se volvió a transcribir
    assert "No puede ser" not in result["text"] and "Mira" in result["text"]
    info = probe_video(worker.video_path(clip["id"]))
    assert (info["width"], info["height"]) == (1080, 1920)
    assert abs(info["duration"] - 3.0) < 0.3


def test_same_file_is_not_queued_twice(config, sample_replay):
    worker, store = make_worker(config)
    assert worker.enqueue_source(str(sample_replay)) is not None
    assert worker.enqueue_source(str(sample_replay)) is None
    assert len(store.all()) == 1


def test_approve_discard_and_restore(config, sample_replay):
    worker, store = make_worker(config)
    clip = worker.enqueue_source(str(sample_replay))
    worker.process(clip["id"])
    store.update(clip["id"], title="Persecución épica")

    approved = worker.approve(clip["id"])
    copy = Path(approved["approved_path"])
    assert approved["status"] == "approved" and copy.exists()
    assert copy.parent.name == "aprobados" and copy.name.startswith("persecucion-epica-")

    discarded = worker.discard(clip["id"])
    assert discarded["status"] == "discarded" and not copy.exists()
    assert worker.restore(clip["id"])["status"] == "ready"


def test_transcription_failure_still_produces_clip(config, sample_replay):
    class Broken:
        def transcribe(self, wav_path):
            raise RuntimeError("modelo no disponible")

    worker, store = make_worker(config, Broken())
    clip = worker.enqueue_source(str(sample_replay))
    result = worker.process(clip["id"])
    assert result["status"] == "ready"
    assert not result["has_captions"]
    assert "Sin subtítulos" in result["warning"]
    assert worker.video_path(clip["id"]).exists()


def test_video_without_audio(config, tmp_path):
    silent = make_video(tmp_path / "mudo.mp4", seconds=2.0, audio_tracks=0)
    worker, store = make_worker(config)
    clip = worker.enqueue_source(str(silent))
    result = worker.process(clip["id"])
    assert result["status"] == "ready" and not result["has_captions"]
    assert probe_video(worker.video_path(clip["id"]))["audio"] == 0


def test_missing_source_reports_error(config, tmp_path):
    worker, store = make_worker(config)
    clip = store.create(str(tmp_path / "no-existe.mkv"))
    result = worker.process(clip["id"])
    assert result["status"] == "error"
