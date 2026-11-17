"""Subtítulos estilo Shorts: tarjetas cortas con la palabra actual resaltada.

Las imágenes se dibujan con Pillow y se superponen con ffmpeg, así no hace
falta que ffmpeg traiga libass ni freetype.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .transcribe import Word

STRIP_W = 1080
STRIP_H = 280
FONT_PATHS = (
    Path(__file__).resolve().parent / "fonts" / "Anton-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Impact.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)
WHITE = (255, 255, 255, 255)
YELLOW = (255, 230, 0, 255)
BLACK = (0, 0, 0, 255)

_END_PUNCT = ".?!…"
_STRIP_CHARS = ",.;:…\"“”"


def display_text(raw: str) -> str:
    """Texto como se dibuja: mayúsculas y sin comas/puntos sueltos."""
    return raw.strip().strip(_STRIP_CHARS).upper()


@dataclass
class Card:
    words: list[Word]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def group_words(
    words: list[Word], max_chars: int = 16, max_words: int = 3, max_gap: float = 0.6
) -> list[Card]:
    """Agrupa palabras en tarjetas cortas que se leen de un vistazo."""
    cards: list[Card] = []
    current: list[Word] = []
    for word in words:
        if not display_text(word.text):
            continue
        if current:
            joined = " ".join(display_text(w.text) for w in current + [word])
            previous = current[-1]
            ends_sentence = previous.text.strip()[-1:] in _END_PUNCT
            if (
                len(current) >= max_words
                or len(joined) > max_chars
                or word.start - previous.end > max_gap
                or ends_sentence
            ):
                cards.append(Card(current))
                current = []
        current.append(word)
    if current:
        cards.append(Card(current))
    return cards


@dataclass
class Frame:
    start: float
    end: float
    card: int | None  # índice de tarjeta, None = sin texto
    active: int = 0  # palabra resaltada dentro de la tarjeta


def build_timeline(
    cards: list[Card], clip_start: float, clip_end: float, tail: float = 0.25
) -> list[Frame]:
    """Línea de tiempo continua desde 0 hasta la duración del recorte."""
    total = max(0.0, clip_end - clip_start)
    frames: list[Frame] = []
    cursor = 0.0

    def push(start: float, end: float, card: int | None, active: int = 0) -> None:
        nonlocal cursor
        start = max(start, cursor)
        end = min(end, total)
        if end - start < 0.02:
            return
        if start - cursor >= 0.02:
            frames.append(Frame(cursor, start, None))
        frames.append(Frame(start, end, card, active))
        cursor = end

    for index, card in enumerate(cards):
        if card.end <= clip_start or card.start >= clip_end:
            continue
        next_start = cards[index + 1].start if index + 1 < len(cards) else float("inf")
        card_end = min(card.end + tail, next_start)
        for position, word in enumerate(card.words):
            begin = word.start
            finish = (
                card.words[position + 1].start
                if position + 1 < len(card.words)
                else card_end
            )
            push(begin - clip_start, finish - clip_start, index, position)
    if total - cursor >= 0.02:
        frames.append(Frame(cursor, total, None))
    return frames


def _font(size: int):
    from PIL import ImageFont

    for path in FONT_PATHS:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_card(card: Card, active: int, path: str) -> None:
    """Dibuja una tarjeta con la palabra `active` en amarillo."""
    from PIL import Image, ImageDraw

    texts = [display_text(w.text) for w in card.words]
    size = 120
    while True:
        font = _font(size)
        space = font.getlength(" ")
        widths = [font.getlength(t) for t in texts]
        total = sum(widths) + space * (len(texts) - 1)
        if total <= STRIP_W - 80 or size <= 48:
            break
        size -= 6
    stroke = max(6, size // 11)
    image = Image.new("RGBA", (STRIP_W, STRIP_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    x = (STRIP_W - total) / 2
    y = STRIP_H / 2
    positions = []
    for text, width in zip(texts, widths):
        positions.append(x)
        x += width + space
    # Primero todos los contornos, luego los rellenos, para que no se tapen.
    for text, px in zip(texts, positions):
        draw.text((px + 4, y + 6), text, font=font, fill=BLACK, anchor="lm",
                  stroke_width=stroke, stroke_fill=BLACK)
    for index, (text, px) in enumerate(zip(texts, positions)):
        draw.text((px, y), text, font=font, anchor="lm",
                  fill=YELLOW if index == active else WHITE)
    image.save(path)


def write_overlay(
    cards: list[Card], clip_start: float, clip_end: float, work_dir: str
) -> str | None:
    """Genera los PNG y la lista ffconcat. Devuelve la ruta de la lista."""
    from PIL import Image

    frames = build_timeline(cards, clip_start, clip_end)
    if not any(f.card is not None for f in frames):
        return None
    os.makedirs(work_dir, exist_ok=True)
    blank = os.path.join(work_dir, "blank.png")
    Image.new("RGBA", (STRIP_W, STRIP_H), (0, 0, 0, 0)).save(blank)
    rendered: dict[tuple[int, int], str] = {}
    lines = ["ffconcat version 1.0"]
    last = blank
    for frame in frames:
        if frame.card is None:
            name = blank
        else:
            key = (frame.card, frame.active)
            if key not in rendered:
                rendered[key] = os.path.join(work_dir, f"c{frame.card:04d}_{frame.active}.png")
                render_card(cards[frame.card], frame.active, rendered[key])
            name = rendered[key]
        lines.append(f"file '{os.path.basename(name)}'")
        lines.append(f"duration {frame.end - frame.start:.3f}")
        last = name
    # ffconcat ignora la duración del último archivo salvo que se repita.
    lines.append(f"file '{os.path.basename(last)}'")
    listing = os.path.join(work_dir, "captions.ffconcat")
    with open(listing, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return listing
