"""Pruebas rápidas de la lógica pura (sin ffmpeg)."""
from __future__ import annotations

from conftest import WORDS

from fabrica import captions, render
from fabrica.autoclip import PeakDetector, to_db
from fabrica.transcribe import Word
from fabrica.worker import slugify


def test_group_words_cuts_on_punctuation_length_and_pauses():
    cards = captions.group_words(WORDS)
    texts = [" ".join(captions.display_text(w.text) for w in c.words) for c in cards]
    assert texts == ["¡NO PUEDE SER!", "MIRA ESE CARRO", "VA VOLANDO"]
    for text in texts:
        assert len(text) <= 16


def test_group_words_respects_word_limit_and_gap():
    words = [Word(i * 0.3, i * 0.3 + 0.25, w) for i, w in enumerate("a b c d e".split())]
    assert [len(c.words) for c in captions.group_words(words)] == [3, 2]
    paused = [Word(0, 0.2, "uno"), Word(2.0, 2.2, "dos")]
    assert [len(c.words) for c in captions.group_words(paused)] == [1, 1]


def test_display_text_keeps_spanish_marks():
    assert captions.display_text("¿Qué,") == "¿QUÉ"
    assert captions.display_text("pasó?") == "PASÓ?"
    assert captions.display_text(" ... ") == ""


def test_timeline_is_continuous_and_covers_clip():
    cards = captions.group_words(WORDS)
    frames = captions.build_timeline(cards, 0.0, 6.0)
    assert frames[0].start == 0.0 and frames[0].card is None
    assert abs(frames[-1].end - 6.0) < 1e-6
    for before, after in zip(frames, frames[1:]):
        assert abs(before.end - after.start) < 1e-6
        assert after.end > after.start
    # cada palabra se resalta mientras se pronuncia
    at = lambda t: next(f for f in frames if f.start <= t < f.end)  # noqa: E731
    assert (at(1.0).card, at(1.0).active) == (0, 1)
    assert at(2.0).card is None
    assert (at(4.0).card, at(4.0).active) == (2, 1)


def test_timeline_shifts_when_trimmed():
    cards = captions.group_words(WORDS)
    frames = captions.build_timeline(cards, 2.0, 5.0)
    assert abs(frames[-1].end - 3.0) < 1e-6
    shown = {f.card for f in frames if f.card is not None}
    assert shown == {1, 2}  # la primera frase quedó fuera del recorte
    first = next(f for f in frames if f.card is not None)
    assert abs(first.start - 0.4) < 1e-6


def test_layout_default_zoom_keeps_captions_out_of_ui_zone():
    lay = render.compute_layout(1920, 1080, 1.5)
    assert not lay.fullscreen
    assert (lay.crop_w, lay.crop_h) == (1280, 1080)
    assert lay.fg_h % 2 == 0 and lay.fg_y % 2 == 0
    assert lay.fg_y + lay.fg_h <= render.OUT_H
    assert lay.caption_y + captions.STRIP_H <= 1500


def test_layout_fullscreen_and_clamping():
    limit = render.max_zoom(1920, 1080)
    assert round(limit, 2) == 3.16
    lay = render.compute_layout(1920, 1080, 99)
    assert lay.fullscreen and lay.fg_h == render.OUT_H and lay.fg_y == 0
    assert abs(lay.crop_w / lay.crop_h - 9 / 16) < 0.01
    assert render.compute_layout(1920, 1080, 0.2).crop_w == 1920


def test_peak_detector_needs_sustained_loudness():
    detector = PeakDetector(threshold_db=-8, hold_ms=300, cooldown_s=40)
    now = 0.0
    fired = []
    for _ in range(4):  # 200 ms: demasiado corto
        fired.append(detector.feed(now, -3))
        now += 0.05
    for _ in range(10):  # silencio largo: se reinicia
        fired.append(detector.feed(now, -40))
        now += 0.05
    assert not any(fired)
    for _ in range(8):  # 400 ms sostenidos
        fired.append(detector.feed(now, -3))
        now += 0.05
    assert fired.count(True) == 1


def test_peak_detector_cooldown_and_short_dips():
    detector = PeakDetector(threshold_db=-8, hold_ms=300, cooldown_s=10)
    levels = [-3, -3, -30, -3, -3, -3, -3, -3]  # un bache de 50 ms no reinicia
    hits = [detector.feed(i * 0.05, db) for i, db in enumerate(levels)]
    assert hits.count(True) == 1
    assert not any(detector.feed(1 + i * 0.05, -3) for i in range(40))  # en enfriamiento
    assert any(detector.feed(12 + i * 0.05, -3) for i in range(10))


def test_to_db():
    assert to_db(1.0) == 0.0
    assert round(to_db(0.5), 1) == -6.0
    assert to_db(0) == -100.0


def test_slugify():
    assert slugify("¡No puede ser! ¿Viste eso?") == "no-puede-ser-viste-eso"
    assert slugify("", "respaldo") == "respaldo"
