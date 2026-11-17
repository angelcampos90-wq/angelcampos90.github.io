"""Render vertical 9:16: juego centrado sobre fondo difuminado + subtítulos."""
from __future__ import annotations

from dataclasses import dataclass

from . import media
from .captions import STRIP_H

OUT_W, OUT_H = 1080, 1920


def _even(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


@dataclass
class Layout:
    crop_w: int
    crop_h: int
    fg_h: int
    fg_y: int
    caption_y: int
    fullscreen: bool


def max_zoom(width: int, height: int) -> float:
    """Zoom con el que el juego llena toda la pantalla vertical."""
    return (OUT_H / OUT_W) * (width / height)


def compute_layout(width: int, height: int, zoom: float) -> Layout:
    limit = max_zoom(width, height)
    zoom = min(max(float(zoom), 1.0), limit)
    fullscreen = zoom >= limit - 0.01
    if fullscreen:
        crop_h = _even(height)
        crop_w = min(_even(width), _even(height * OUT_W / OUT_H))
        fg_h, fg_y = OUT_H, 0
    else:
        crop_w = min(_even(width), _even(width / zoom))
        crop_h = _even(height)
        fg_h = min(OUT_H, _even(OUT_W * crop_h / crop_w))
        fg_y = _even((OUT_H - fg_h) * 0.30)
    # Los subtítulos van bajo el juego, pero fuera de la zona que tapan los
    # botones y la descripción de TikTok/Shorts (parte baja de la pantalla).
    caption_center = min(fg_y + fg_h + 150, 1340)
    return Layout(crop_w, crop_h, fg_h, fg_y, caption_center - STRIP_H // 2, fullscreen)


def build_filter(info: media.MediaInfo, zoom: float, with_captions: bool) -> str:
    lay = compute_layout(info.width, info.height, zoom)
    head = "[0:v]format=yuv420p"
    if info.fps > 61:
        head += ",fps=60"
    parts = []
    if lay.fullscreen:
        parts.append(
            f"{head},crop={lay.crop_w}:{lay.crop_h},"
            f"scale={OUT_W}:{OUT_H}:flags=lanczos,setsar=1[base]"
        )
    else:
        parts.append(f"{head},split=2[bgsrc][fgsrc]")
        parts.append(
            "[bgsrc]scale=216:384:force_original_aspect_ratio=increase,"
            "crop=216:384,gblur=sigma=6,"
            f"scale={OUT_W}:{OUT_H}:flags=bilinear,lutyuv=y=val*0.5,setsar=1[bg]"
        )
        parts.append(
            f"[fgsrc]crop={lay.crop_w}:{lay.crop_h},"
            f"scale={OUT_W}:{lay.fg_h}:flags=lanczos,setsar=1[fg]"
        )
        parts.append(f"[bg][fg]overlay=0:{lay.fg_y}[base]")
    if with_captions:
        parts.append(
            f"[base][1:v]overlay=0:{lay.caption_y}:eof_action=pass:format=auto[capped]"
        )
        parts.append("[capped]format=yuv420p,setsar=1[v]")
    else:
        parts.append("[base]format=yuv420p,setsar=1[v]")
    return ";".join(parts)


def render_vertical(
    src: str,
    dst: str,
    info: media.MediaInfo,
    *,
    zoom: float,
    start: float,
    end: float,
    captions_list: str | None = None,
) -> None:
    duration = max(0.1, end - start)
    graph = build_filter(info, zoom, bool(captions_list))
    base = [media.tool("ffmpeg"), "-y", "-v", "error",
            "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(src)]
    if captions_list:
        base += ["-f", "concat", "-safe", "0", "-i", str(captions_list)]
    base += ["-filter_complex", graph, "-map", "[v]"]
    audio = []
    if info.audio_streams > 0:
        audio = ["-map", "0:a:0", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                 "-ar", "48000", "-c:a", "aac", "-b:a", "160k"]
    tail = ["-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-t", f"{duration:.3f}", str(dst)]
    last_error: Exception | None = None
    for encoder in media.video_encoder_options():
        try:
            media.run(base + audio + encoder + tail, timeout=1800)
            return
        except media.MediaError as exc:
            last_error = exc
    raise media.MediaError(str(last_error))
