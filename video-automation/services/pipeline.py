"""
services/pipeline.py
─────────────────────
Görevi: script_processor, audio_generator ve image_generator servislerini
        tek bir akışta birleştiren Core Engine orkestratörü.

Kullanım (CLI):
    python -m services.pipeline --text "Hikayem buraya" --title "Video Başlığı"

Kullanım (import):
    from services.pipeline import run_core_pipeline
    result = run_core_pipeline(text="...", title="...")
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pathlib import Path as _Path
from dotenv import load_dotenv
from loguru import logger

from services.script_processor import process_script, Scene
from services.audio_generator import generate_all_audio, get_audio_duration
from services.image_generator import generate_all_images

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

ImageProvider = Literal["stability", "openai", "huggingface"]
TtsProvider   = Literal["openai", "elevenlabs"]


# ── Sonuç Veri Sınıfı ─────────────────────────────────────────────────────

@dataclass
class SceneAssets:
    """Tek bir sahnenin üretilmiş varlıklarını taşır."""
    scene_id: int
    voiceover_text: str
    visual_prompt: str
    audio_path: Path
    image_path: Path
    audio_duration: float = 0.0   # saniye cinsinden ses süresi


@dataclass
class PipelineResult:
    """run_core_pipeline() fonksiyonunun tam çıktısı."""
    title: str
    scenes: list[SceneAssets] = field(default_factory=list)
    elapsed_seconds: float = 0.0

    @property
    def total_duration(self) -> float:
        """Tüm sahnelerin toplam ses süresi (saniye)."""
        return sum(s.audio_duration for s in self.scenes)

    def summary(self) -> str:
        lines = [
            f"─── Pipeline Sonucu: {self.title} ───",
            f"  Sahne sayısı   : {len(self.scenes)}",
            f"  Toplam süre    : {self.total_duration:.1f}s",
            f"  İşlem süresi   : {self.elapsed_seconds:.1f}s",
            "",
        ]
        for s in self.scenes:
            lines.append(
                f"  [{s.scene_id:02d}] {s.audio_duration:.1f}s | "
                f"ses: {s.audio_path.name} | "
                f"görsel: {s.image_path.name}"
            )
        return "\n".join(lines)


# ── Ana Pipeline Fonksiyonu ────────────────────────────────────────────────

def run_core_pipeline(
    text: str,
    title: str = "Kısa Video",
    max_scenes: int = 8,
    tts_provider: TtsProvider | None = None,
    image_provider: ImageProvider | None = None,
    overwrite: bool = False,
) -> PipelineResult:
    """
    Metin → Sahneler → Ses + Görsel pipeline'ını çalıştırır.

    Bu fonksiyon video birleştirme (video_composer) aşamasından önceki
    tüm adımları kapsar; çıktı olarak PipelineResult döndürür.

    Parameters
    ----------
    text : str
        İşlenecek ham metin.
    title : str
        Video başlığı (metadata ve loglama için).
    max_scenes : int
        Maksimum sahne sayısı (varsayılan: 8).
    tts_provider : "openai" | "elevenlabs" | None
        None ise TTS_PROVIDER env var kullanılır.
    image_provider : "stability" | "openai" | "huggingface" | None
        None ise IMAGE_PROVIDER env var kullanılır.
    overwrite : bool
        True ise varolan ses/görsel dosyaları yeniden üretilir.

    Returns
    -------
    PipelineResult
        Tüm sahne varlıklarını ve pipeline meta bilgilerini içerir.

    Raises
    ------
    ValueError
        Girdi doğrulama hatası.
    RuntimeError
        Herhangi bir API çağrısı kalıcı olarak başarısız olursa.
    """
    _validate_env()

    start_time = time.perf_counter()
    logger.info(f"[Pipeline] ▶ Başlıyor — '{title}' | max_scenes={max_scenes}")

    # ── Adım 1: Metin → Sahneler ──────────────────────────────────────────
    logger.info("[Pipeline] Adım 1/3 — Metin sahnelere bölünüyor...")
    try:
        script = process_script(text, max_scenes=max_scenes)
    except Exception as e:
        raise RuntimeError(f"[Adım 1] Senaryo işleme hatası: {e}") from e

    scenes: list[Scene] = script["scenes"]
    logger.info(f"[Pipeline] {len(scenes)} sahne oluşturuldu.")

    # ── Adım 2: Sahneler → Ses dosyaları ──────────────────────────────────
    logger.info("[Pipeline] Adım 2/3 — Seslendirme üretiliyor...")
    try:
        audio_paths = generate_all_audio(
            scenes,
            provider=tts_provider,
            overwrite=overwrite,
        )
    except Exception as e:
        raise RuntimeError(f"[Adım 2] Ses üretim hatası: {e}") from e

    # ── Adım 3: Sahneler → Görsel dosyaları ───────────────────────────────
    logger.info("[Pipeline] Adım 3/3 — Görseller üretiliyor...")
    try:
        image_paths = generate_all_images(
            scenes,
            provider=image_provider,
            overwrite=overwrite,
        )
    except Exception as e:
        raise RuntimeError(f"[Adım 3] Görsel üretim hatası: {e}") from e

    # ── Sonuçları birleştir ────────────────────────────────────────────────
    scene_assets: list[SceneAssets] = []
    for scene, audio_path, image_path in zip(scenes, audio_paths, image_paths):
        duration = get_audio_duration(audio_path)
        scene_assets.append(
            SceneAssets(
                scene_id=scene["scene_id"],
                voiceover_text=scene["voiceover_text"],
                visual_prompt=scene["visual_prompt"],
                audio_path=audio_path,
                image_path=image_path,
                audio_duration=duration,
            )
        )

    elapsed = time.perf_counter() - start_time
    result  = PipelineResult(title=title, scenes=scene_assets, elapsed_seconds=elapsed)

    logger.success(f"[Pipeline] ✓ Tamamlandı ({elapsed:.1f}s)")
    logger.info(result.summary())

    return result


# ── Ortam Değişkeni Doğrulama ──────────────────────────────────────────────

def _validate_env() -> None:
    """
    Gerekli API anahtarlarının varlığını kontrol eder.
    Eksik değişkenler için açıklayıcı hata mesajı üretir.
    """
    errors: list[str] = []

    # GPT-4o her zaman gerekli (senaryo bölme)
    if not os.getenv("OPENAI_API_KEY"):
        errors.append("OPENAI_API_KEY — GPT-4o senaryo bölme için zorunlu")

    # Ses: provider'a göre
    tts = os.getenv("TTS_PROVIDER", "openai").lower()
    if tts == "elevenlabs":
        if not os.getenv("ELEVENLABS_API_KEY"):
            errors.append("ELEVENLABS_API_KEY — TTS_PROVIDER=elevenlabs seçildi")
        if not os.getenv("ELEVENLABS_VOICE_ID"):
            errors.append("ELEVENLABS_VOICE_ID — TTS_PROVIDER=elevenlabs seçildi")
    # openai TTS → aynı OPENAI_API_KEY yeterli

    # Görsel: provider'a göre
    img = os.getenv("IMAGE_PROVIDER", "stability").lower()
    if img == "stability" and not os.getenv("STABILITY_API_KEY"):
        errors.append("STABILITY_API_KEY — IMAGE_PROVIDER=stability seçildi")
    elif img == "huggingface" and not os.getenv("HUGGINGFACE_TOKEN"):
        errors.append("HUGGINGFACE_TOKEN — IMAGE_PROVIDER=huggingface seçildi (opsiyonel ama önerilir)")

    if errors:
        msg = (
            "Eksik ortam değişkenleri tespit edildi.\n"
            ".env dosyanı kontrol et:\n"
            + "\n".join(f"  ✗ {e}" for e in errors)
        )
        raise RuntimeError(msg)

    logger.debug("[Pipeline] Ortam değişkenleri doğrulandı ✓")


# ── CLI ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Core Pipeline: Metin → Sahneler → Ses + Görsel"
    )
    parser.add_argument("--text",   "-t", required=True,
                        help="İşlenecek metin veya .txt dosya yolu")
    parser.add_argument("--title",  "-T", default="Kısa Video",
                        help="Video başlığı")
    parser.add_argument("--scenes", "-s", type=int, default=8,
                        help="Maksimum sahne sayısı (varsayılan: 8)")
    parser.add_argument("--tts",    choices=["openai", "elevenlabs"], default=None,
                        help="TTS provider (yoksa .env TTS_PROVIDER kullanılır)")
    parser.add_argument("--images", choices=["stability", "openai", "huggingface"], default=None,
                        help="Görsel provider (yoksa .env IMAGE_PROVIDER kullanılır)")
    parser.add_argument("--overwrite", action="store_true",
                        help="Varolan dosyaları yeniden üret")

    args = parser.parse_args()

    # Dosya yolu verilmişse oku
    input_text = args.text
    p = Path(input_text)
    if p.exists() and p.suffix == ".txt":
        input_text = p.read_text(encoding="utf-8")
        logger.info(f"Dosyadan okundu: {p} ({len(input_text)} karakter)")

    result = run_core_pipeline(
        text=input_text,
        title=args.title,
        max_scenes=args.scenes,
        tts_provider=args.tts,
        image_provider=args.images,
        overwrite=args.overwrite,
    )

    print("\n" + result.summary())
