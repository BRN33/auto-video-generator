"""
video_composer.py
─────────────────
Görevi: Görsel + ses + altyazıları birleştirerek 1080x1920 dikey video üretir.
        Her sahne için ayrı klip oluşturur, sonra hepsini birleştirir.

Giriş : List[Scene], sahne ses yolları, sahne görsel yolları, altyazı segmentleri
Çıkış : Path — nihai video dosyasının yolu
"""

from __future__ import annotations
from pathlib import Path
from typing import List

import numpy as np
from moviepy.editor import (
    ImageClip, AudioFileClip, CompositeVideoClip,
    concatenate_videoclips, TextClip, VideoFileClip,
)
from PIL import Image
from loguru import logger

from config import OUTPUT_DIR, FONTS_DIR, video_cfg, subtitle_cfg
from modules.text_processor import Scene
from modules.subtitle_generator import SubtitleSegment


def compose_scene_clip(
    scene: Scene,
    image_path: Path,
    audio_path: Path,
    subtitles: List[SubtitleSegment],
) -> CompositeVideoClip:
    """
    Tek bir sahne için video klibi oluşturur.
    - Görsel: tam ekran (1080x1920) ile kaplıdır.
    - Ses: TTS ses dosyası.
    - Altyazı: zaman damgalı metin overlay.

    Returns
    -------
    CompositeVideoClip
    """
    audio_clip = AudioFileClip(str(audio_path))
    duration   = audio_clip.duration

    # Görseli boyutlandır
    img = _resize_to_vertical(image_path)
    img_clip = (
        ImageClip(np.array(img))
        .set_duration(duration)
        .set_fps(video_cfg.fps)
    )

    # Altyazı katmanları
    subtitle_clips = _build_subtitle_clips(subtitles, duration)

    # Kompozit klip
    layers = [img_clip] + subtitle_clips
    composite = CompositeVideoClip(layers, size=(video_cfg.width, video_cfg.height))
    composite = composite.set_audio(audio_clip)

    logger.debug(f"[COMPOSE] Sahne {scene.index} klibi hazır ({duration:.1f}s)")
    return composite


def _resize_to_vertical(image_path: Path) -> Image.Image:
    """Görseli 1080x1920 dikey formata sığdırır, boşlukları siyahla doldurur."""
    img = Image.open(str(image_path)).convert("RGB")
    target_w, target_h = video_cfg.width, video_cfg.height
    img.thumbnail((target_w, target_h), Image.LANCZOS)

    canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
    paste_x = (target_w - img.width) // 2
    paste_y = (target_h - img.height) // 2
    canvas.paste(img, (paste_x, paste_y))
    return canvas


def _build_subtitle_clips(
    subtitles: List[SubtitleSegment],
    total_duration: float,
) -> List[TextClip]:
    """Altyazı segmentlerini MoviePy TextClip listesine dönüştürür."""
    clips: List[TextClip] = []
    font_path = str(FONTS_DIR / subtitle_cfg.font_name)

    y_pos = int(video_cfg.height * subtitle_cfg.position_y_ratio)

    for seg in subtitles:
        if seg.start >= total_duration:
            continue
        end = min(seg.end, total_duration)

        txt = TextClip(
            seg.text,
            fontsize=subtitle_cfg.font_size,
            font=font_path,
            color=subtitle_cfg.font_color,
            stroke_color=subtitle_cfg.stroke_color,
            stroke_width=subtitle_cfg.stroke_width,
            method="caption",
            size=(video_cfg.width - 80, None),
            align="center",
        )
        txt = (
            txt
            .set_start(seg.start)
            .set_end(end)
            .set_position(("center", y_pos))
        )
        clips.append(txt)

    return clips


def merge_and_export(
    scene_clips: List[CompositeVideoClip],
    output_name: str = "final_video.mp4",
) -> Path:
    """
    Tüm sahne kliplerini birleştirir ve nihai MP4 dosyasını dışa aktarır.

    Returns
    -------
    Path
        Kaydedilen video dosyasının tam yolu.
    """
    out_path = OUTPUT_DIR / output_name
    logger.info(f"[EXPORT] {len(scene_clips)} sahne birleştiriliyor → {out_path.name}")

    final = concatenate_videoclips(scene_clips, method="compose")
    final.write_videofile(
        str(out_path),
        fps=video_cfg.fps,
        codec=video_cfg.codec,
        audio_codec=video_cfg.audio_codec,
        bitrate=video_cfg.bitrate,
        threads=4,
        logger=None,
    )

    logger.success(f"[EXPORT] Video hazır: {out_path}")
    return out_path
