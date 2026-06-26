"""
services/audio_generator.py
────────────────────────────
Görevi: script_processor.py'dan gelen voiceover_text'leri
        OpenAI TTS veya ElevenLabs API ile mp3 dosyalarına dönüştürür.

Çıktı: assets/audio/scene_01.mp3, scene_02.mp3, ...

Kullanım:
    from services.audio_generator import generate_all_audio
    audio_paths = generate_all_audio(scenes)
    # -> ["assets/audio/scene_01.mp3", "assets/audio/scene_02.mp3", ...]

Provider seçimi .env dosyasındaki TTS_PROVIDER değişkeniyle yapılır:
    TTS_PROVIDER=openai   (varsayılan)
    TTS_PROVIDER=elevenlabs
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Literal

from pathlib import Path as _Path
from dotenv import load_dotenv
from loguru import logger

from services.script_processor import Scene

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

# ── Sabitler ───────────────────────────────────────────────────────────────
AUDIO_DIR = Path("assets/audio")
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

TtsProvider = Literal["openai", "elevenlabs"]

# OpenAI TTS ayarları (config.py'den bağımsız, burada da yönetilebilir)
OPENAI_TTS_MODEL  = os.getenv("OPENAI_TTS_MODEL",  "tts-1-hd")
OPENAI_TTS_VOICE  = os.getenv("OPENAI_TTS_VOICE",  "onyx")   # alloy | echo | fable | onyx | nova | shimmer
OPENAI_TTS_SPEED  = float(os.getenv("OPENAI_TTS_SPEED", "1.0"))

# ElevenLabs ayarları
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "")   # ElevenLabs panel'inden al


# ── Ana Fonksiyon ──────────────────────────────────────────────────────────

def generate_all_audio(
    scenes: list[Scene],
    provider: TtsProvider | None = None,
    overwrite: bool = False,
) -> list[Path]:
    """
    Tüm sahneler için TTS sesi üretir.

    Parameters
    ----------
    scenes : list[Scene]
        script_processor.process_script() çıktısındaki sahneler.
    provider : "openai" | "elevenlabs" | None
        None ise TTS_PROVIDER env var'ından okunur; yoksa "openai" kullanılır.
    overwrite : bool
        True ise varolan ses dosyaları yeniden üretilir.

    Returns
    -------
    list[Path]
        Her sahne için kaydedilen mp3 dosya yolları (scene_id sırasına göre).
    """
    if not scenes:
        raise ValueError("Sahne listesi boş. Önce process_script() çalıştır.")

    resolved_provider: TtsProvider = provider or os.getenv("TTS_PROVIDER", "openai").lower()  # type: ignore
    if resolved_provider not in ("openai", "elevenlabs"):
        raise ValueError(f"Geçersiz TTS provider: '{resolved_provider}'. 'openai' veya 'elevenlabs' kullan.")

    logger.info(f"[AudioGenerator] {len(scenes)} sahne için ses üretiliyor (provider: {resolved_provider})...")

    audio_paths: list[Path] = []

    for scene in scenes:
        out_path = AUDIO_DIR / f"scene_{scene['scene_id']:02d}.mp3"

        if out_path.exists() and not overwrite:
            logger.debug(f"[AudioGenerator] Sahne {scene['scene_id']} zaten var, atlanıyor → {out_path.name}")
            audio_paths.append(out_path)
            continue

        try:
            if resolved_provider == "openai":
                _generate_openai(scene, out_path)
            else:
                _generate_elevenlabs(scene, out_path)

            audio_paths.append(out_path)

        except Exception as e:
            logger.error(f"[AudioGenerator] Sahne {scene['scene_id']} ses üretimi başarısız: {e}")
            raise RuntimeError(
                f"Sahne {scene['scene_id']} için TTS hatası ({resolved_provider}): {e}"
            ) from e

    logger.success(f"[AudioGenerator] {len(audio_paths)} ses dosyası hazır → {AUDIO_DIR}/")
    return audio_paths


# ── OpenAI TTS ─────────────────────────────────────────────────────────────

def _generate_openai(scene: Scene, out_path: Path) -> None:
    """OpenAI TTS API ile ses üretir."""
    from openai import OpenAI, APIError, RateLimitError, APITimeoutError

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY ortam değişkeni ayarlanmamış.")

    client = OpenAI(api_key=api_key)
    text   = scene["voiceover_text"].strip()

    if not text:
        raise ValueError(f"Sahne {scene['scene_id']} için voiceover_text boş.")

    logger.info(f"[TTS/OpenAI] Sahne {scene['scene_id']} → '{text[:50]}{'...' if len(text)>50 else ''}'")

    try:
        response = client.audio.speech.create(
            model=OPENAI_TTS_MODEL,
            voice=OPENAI_TTS_VOICE,     # type: ignore[arg-type]
            input=text,
            speed=OPENAI_TTS_SPEED,
            response_format="mp3",
        )
        response.stream_to_file(str(out_path))

    except RateLimitError:
        logger.warning("[TTS/OpenAI] Hız sınırı aşıldı, 10s beklenip yeniden deneniyor...")
        time.sleep(10)
        response = client.audio.speech.create(
            model=OPENAI_TTS_MODEL,
            voice=OPENAI_TTS_VOICE,     # type: ignore[arg-type]
            input=text,
            speed=OPENAI_TTS_SPEED,
            response_format="mp3",
        )
        response.stream_to_file(str(out_path))

    except (APIError, APITimeoutError) as e:
        raise RuntimeError(f"OpenAI TTS API hatası: {e}") from e

    logger.success(f"[TTS/OpenAI] Sahne {scene['scene_id']} → {out_path.name}")


# ── ElevenLabs TTS ─────────────────────────────────────────────────────────

def _generate_elevenlabs(scene: Scene, out_path: Path) -> None:
    """ElevenLabs API ile ses üretir."""
    try:
        import requests
    except ImportError as e:
        raise RuntimeError("'requests' paketi yüklü değil: pip install requests") from e

    api_key  = os.getenv("ELEVENLABS_API_KEY", "")
    voice_id = ELEVENLABS_VOICE_ID

    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY ortam değişkeni ayarlanmamış.")
    if not voice_id:
        raise RuntimeError("ELEVENLABS_VOICE_ID ortam değişkeni ayarlanmamış.")

    text = scene["voiceover_text"].strip()
    if not text:
        raise ValueError(f"Sahne {scene['scene_id']} için voiceover_text boş.")

    logger.info(f"[TTS/ElevenLabs] Sahne {scene['scene_id']} → '{text[:50]}{'...' if len(text)>50 else ''}'")

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75,
            "style": 0.0,
            "use_speaker_boost": True,
        },
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=60)
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(
            f"ElevenLabs API HTTP hatası {resp.status_code}: {resp.text[:200]}"
        ) from e
    except requests.exceptions.Timeout as e:
        raise RuntimeError("ElevenLabs API isteği zaman aşımına uğradı.") from e
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"ElevenLabs API bağlantı hatası: {e}") from e

    out_path.write_bytes(resp.content)
    logger.success(f"[TTS/ElevenLabs] Sahne {scene['scene_id']} → {out_path.name}")


# ── Yardımcı ──────────────────────────────────────────────────────────────

def get_audio_duration(audio_path: Path) -> float:
    """
    Bir mp3 dosyasının süresini saniye cinsinden döndürür.

    Requires: pydub
    """
    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_file(str(audio_path))
        return len(audio) / 1000.0
    except Exception as e:
        logger.warning(f"[AudioGenerator] Süre okunamadı ({audio_path.name}): {e}")
        return 0.0
