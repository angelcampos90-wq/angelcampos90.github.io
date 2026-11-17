"""Transcripción local con Whisper (faster-whisper)."""
from __future__ import annotations

import os
import threading
from dataclasses import asdict, dataclass


@dataclass
class Word:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


class TranscriberUnavailable(RuntimeError):
    pass


class Transcriber:
    """Carga el modelo una sola vez (la primera vez se descarga de internet)."""

    def __init__(self, model_name: str = "small", language: str = "es"):
        self.model_name = model_name
        self.language = language
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - depende de la instalación
                raise TranscriberUnavailable(
                    "Falta faster-whisper. Ejecuta instalar.command."
                ) from exc
            threads = max(1, min(8, os.cpu_count() or 4))
            self._model = WhisperModel(
                self.model_name, device="cpu", compute_type="int8", cpu_threads=threads
            )
        return self._model

    @staticmethod
    def load_wav(wav_path: str):
        """Lee el WAV mono de 16 kHz que genera ffmpeg.

        Se le pasa el audio ya decodificado a Whisper para no depender de PyAV,
        cuyas versiones nuevas rompen la lectura de archivos de faster-whisper.
        """
        import wave

        import numpy as np

        with wave.open(str(wav_path), "rb") as handle:
            if (handle.getframerate(), handle.getnchannels(), handle.getsampwidth()) != (16000, 1, 2):
                raise ValueError("Se esperaba audio WAV mono de 16 kHz y 16 bits.")
            raw = handle.readframes(handle.getnframes())
        return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    def transcribe(self, wav_path: str) -> list[Word]:
        with self._lock:
            model = self._load()
            segments, _info = model.transcribe(
                self.load_wav(wav_path),
                language=self.language or None,
                word_timestamps=True,
                vad_filter=True,
                condition_on_previous_text=False,
                beam_size=5,
            )
            words: list[Word] = []
            for segment in segments:
                for item in segment.words or []:
                    text = (item.word or "").strip()
                    if text:
                        words.append(Word(float(item.start), float(item.end), text))
            return words
