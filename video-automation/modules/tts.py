"""
tts.py
──────
Görevi: Her sahnenin seslendirme metnini OpenAI TTS API'sine gönderir,
        ses dosyasını TEMP_DIR'e kaydeder ve dosya yolunu döndürür.

Giriş : Scene nesnesi
Çıkış : Path — üretilen ses dosyasının yolu
"""

from __future__ import annotations
from pathlib import Path

from openai import OpenAI
from loguru import logger

from config import OPENAI_API_KEY, TEMP_DIR, tts_cfg
from modules.text_processor import Scene

_client = OpenAI(api_key=OPENAI_API_KEY)


def generate_audio(scene: Scene) -> Path:
    """
    Scene.narration metnini TTS ile sese dönüştürür.

    Returns
    -------
    Path
        Kaydedilen ses dosyasının tam yolu.
    """
    out_path = TEMP_DIR / f"scene_{scene.index:02d}_audio.{tts_cfg.output_format}"

    if out_path.exists():
        logger.debug(f"[TTS] Sahne {scene.index} ses dosyası zaten var, atlanıyor.")
        return out_path

    logger.info(f"[TTS] Sahne {scene.index} seslendiriliyor...")

    response = _client.audio.speech.create(
        model=tts_cfg.model,
        voice=tts_cfg.voice,
        input=scene.narration,
        speed=tts_cfg.speed,
        response_format=tts_cfg.output_format,
    )

    response.stream_to_file(str(out_path))
    logger.success(f"[TTS] Sahne {scene.index} → {out_path.name}")
    return out_path


def get_audio_duration(audio_path: Path) -> float:
    """Ses dosyasının süresini saniye cinsinden döndürür."""
    from pydub import AudioSegment
    audio = AudioSegment.from_file(str(audio_path))
    return len(audio) / 1000.0
