"""
subtitle_generator.py
─────────────────────
Görevi: OpenAI Whisper kullanarak ses dosyasından zaman damgalı (word-level)
        altyazı çıkarır; bunları SRT formatında kaydeder ve
        video composer'a hazır hale getirir.

Giriş : Ses dosyası yolu (Path)
Çıkış : List[SubtitleSegment] ve .srt dosyası yolu
"""

from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import List

import srt
import datetime
import whisper
from loguru import logger

from config import TEMP_DIR, subtitle_cfg


@dataclass
class SubtitleSegment:
    start: float    # saniye
    end: float      # saniye
    text: str


def transcribe_audio(audio_path: Path, scene_index: int) -> List[SubtitleSegment]:
    """
    Whisper ile ses dosyasını transkrip eder; kelime seviyesinde zamanlama üretir.

    Returns
    -------
    List[SubtitleSegment]
    """
    logger.info(f"[SUB] Sahne {scene_index} transkrip ediliyor (Whisper/{subtitle_cfg.whisper_model})...")

    model = whisper.load_model(subtitle_cfg.whisper_model)
    result = model.transcribe(
        str(audio_path),
        language="tr",
        word_timestamps=True,
    )

    segments: List[SubtitleSegment] = []

    for seg in result["segments"]:
        words = seg.get("words", [])
        if not words:
            segments.append(SubtitleSegment(
                start=seg["start"],
                end=seg["end"],
                text=seg["text"].strip(),
            ))
            continue

        # Kelime başına altyazı: max_chars_per_line sınırına göre grupla
        current_group: List[dict] = []
        current_len = 0

        for w in words:
            word_text = w["word"].strip()
            if current_len + len(word_text) + 1 > subtitle_cfg.max_chars_per_line and current_group:
                _flush_group(current_group, segments)
                current_group = []
                current_len = 0
            current_group.append(w)
            current_len += len(word_text) + 1

        if current_group:
            _flush_group(current_group, segments)

    # SRT dosyasına yaz
    srt_path = _save_srt(segments, scene_index)
    logger.success(f"[SUB] Sahne {scene_index} → {len(segments)} segment, {srt_path.name}")
    return segments


def _flush_group(words: list, segments: List[SubtitleSegment]) -> None:
    text = " ".join(w["word"].strip() for w in words)
    segments.append(SubtitleSegment(
        start=words[0]["start"],
        end=words[-1]["end"],
        text=text,
    ))


def _save_srt(segments: List[SubtitleSegment], scene_index: int) -> Path:
    srt_path = TEMP_DIR / f"scene_{scene_index:02d}_subtitles.srt"
    srt_subs = [
        srt.Subtitle(
            index=i + 1,
            start=datetime.timedelta(seconds=s.start),
            end=datetime.timedelta(seconds=s.end),
            content=s.text,
        )
        for i, s in enumerate(segments)
    ]
    srt_path.write_text(srt.compose(srt_subs), encoding="utf-8")
    return srt_path
