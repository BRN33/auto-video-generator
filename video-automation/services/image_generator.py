"""
services/image_generator.py
─────────────────────────────
Görevi: script_processor.py'dan gelen visual_prompt'ları kullanarak
        dikey (9:16 → 1024×1792 piksel) görseller üretir.

Çıktı: assets/images/scene_01.png, scene_02.png, ...

Desteklenen Providerlar (.env → IMAGE_PROVIDER):
    stability   → Stability AI REST API  (varsayılan)
    openai      → DALL-E 3
    huggingface → HuggingFace Diffusers (yerel GPU)

Kullanım:
    from services.image_generator import generate_all_images
    image_paths = generate_all_images(scenes)
"""

from __future__ import annotations

import base64
import io
import os
import time
from pathlib import Path
from typing import Literal

from pathlib import Path as _Path
from dotenv import load_dotenv
from loguru import logger
from PIL import Image

from services.script_processor import Scene

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

# ── Sabitler ───────────────────────────────────────────────────────────────
IMAGE_DIR = Path("assets/images")
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

ImageProvider = Literal["stability", "openai", "huggingface"]

# Dikey 9:16 hedef boyutlar
TARGET_WIDTH  = 1024
TARGET_HEIGHT = 1792

# Stability AI sabit model adı
STABILITY_MODEL = "stable-diffusion-xl-1024-v1-0"

# DALL-E 3 sadece belirli boyutları destekler; en yakın dikey: 1024x1792
DALLE_SIZE = "1024x1792"

# HuggingFace
HF_MODEL = os.getenv("HF_MODEL", "stabilityai/stable-diffusion-xl-base-1.0")


# ── Ana Fonksiyon ──────────────────────────────────────────────────────────

def generate_all_images(
    scenes: list[Scene],
    provider: ImageProvider | None = None,
    overwrite: bool = False,
) -> list[Path]:
    """
    Tüm sahneler için görsel üretir.

    Parameters
    ----------
    scenes : list[Scene]
        script_processor.process_script() çıktısındaki sahneler.
    provider : "stability" | "openai" | "huggingface" | None
        None ise IMAGE_PROVIDER env var'ından okunur; yoksa "stability" kullanılır.
    overwrite : bool
        True ise varolan görsel dosyaları yeniden üretilir.

    Returns
    -------
    list[Path]
        Her sahne için kaydedilen PNG dosya yolları.
    """
    if not scenes:
        raise ValueError("Sahne listesi boş. Önce process_script() çalıştır.")

    resolved_provider: ImageProvider = (
        provider or os.getenv("IMAGE_PROVIDER", "stability").lower()  # type: ignore
    )
    if resolved_provider not in ("stability", "openai", "huggingface"):
        raise ValueError(
            f"Geçersiz IMAGE_PROVIDER: '{resolved_provider}'. "
            "'stability', 'openai' veya 'huggingface' kullan."
        )

    logger.info(
        f"[ImageGenerator] {len(scenes)} sahne için görsel üretiliyor "
        f"(provider: {resolved_provider}, boyut: {TARGET_WIDTH}×{TARGET_HEIGHT})..."
    )

    image_paths: list[Path] = []

    for scene in scenes:
        out_path = IMAGE_DIR / f"scene_{scene['scene_id']:02d}.png"

        if out_path.exists() and not overwrite:
            logger.debug(f"[ImageGenerator] Sahne {scene['scene_id']} zaten var, atlanıyor → {out_path.name}")
            image_paths.append(out_path)
            continue

        prompt = scene["visual_prompt"].strip()
        if not prompt:
            raise ValueError(f"Sahne {scene['scene_id']} için visual_prompt boş.")

        try:
            if resolved_provider == "stability":
                _generate_stability(scene["scene_id"], prompt, out_path)
            elif resolved_provider == "openai":
                _generate_dalle(scene["scene_id"], prompt, out_path)
            else:
                _generate_huggingface(scene["scene_id"], prompt, out_path)

            image_paths.append(out_path)

        except Exception as e:
            logger.error(f"[ImageGenerator] Sahne {scene['scene_id']} görsel üretimi başarısız: {e}")
            raise RuntimeError(
                f"Sahne {scene['scene_id']} için görsel hatası ({resolved_provider}): {e}"
            ) from e

    logger.success(f"[ImageGenerator] {len(image_paths)} görsel hazır → {IMAGE_DIR}/")
    return image_paths


# ── Stability AI ────────────────────────────────────────────────────────────

def _generate_stability(scene_id: int, prompt: str, out_path: Path) -> None:
    """Stability AI REST API (SDXL) ile görsel üretir."""
    try:
        import requests
    except ImportError as e:
        raise RuntimeError("'requests' paketi yüklü değil.") from e

    api_key = os.getenv("STABILITY_API_KEY", "")
    if not api_key:
        raise RuntimeError("STABILITY_API_KEY ortam değişkeni ayarlanmamış.")

    logger.info(f"[IMG/Stability] Sahne {scene_id} üretiliyor...")

    url = f"https://api.stability.ai/v1/generation/{STABILITY_MODEL}/text-to-image"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "text_prompts": [
            {"text": prompt,                       "weight": 1.0},
            {"text": "blurry, low quality, nsfw",  "weight": -1.0},
        ],
        "cfg_scale":    7,
        "height":       TARGET_HEIGHT,
        "width":        TARGET_WIDTH,
        "samples":      1,
        "steps":        30,
        "style_preset": "cinematic",
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=120)
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(
            f"Stability AI HTTP {resp.status_code}: {resp.text[:300]}"
        ) from e
    except requests.exceptions.Timeout as e:
        raise RuntimeError("Stability AI isteği zaman aşımına uğradı (120s).") from e
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"Stability AI bağlantı hatası: {e}") from e

    data = resp.json()
    artifacts = data.get("artifacts", [])
    if not artifacts:
        raise RuntimeError("Stability AI hiç görsel döndürmedi.")

    image_b64 = artifacts[0]["base64"]
    image_bytes = base64.b64decode(image_b64)
    _save_as_png(image_bytes, out_path)
    logger.success(f"[IMG/Stability] Sahne {scene_id} → {out_path.name}")


# ── DALL-E 3 ────────────────────────────────────────────────────────────────

def _generate_dalle(scene_id: int, prompt: str, out_path: Path) -> None:
    """OpenAI DALL-E 3 ile dikey görsel üretir."""
    import requests as req
    from openai import OpenAI, APIError, RateLimitError

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY ortam değişkeni ayarlanmamış.")

    client = OpenAI(api_key=api_key)
    enhanced_prompt = (
        f"Vertical 9:16 portrait format. {prompt} "
        "Photorealistic, cinematic lighting, ultra-detailed. "
        "Do NOT add any text or watermarks."
    )

    logger.info(f"[IMG/DALL-E 3] Sahne {scene_id} üretiliyor...")

    try:
        response = client.images.generate(
            model="dall-e-3",
            prompt=enhanced_prompt[:4000],
            size=DALLE_SIZE,          # type: ignore[arg-type]
            quality="hd",
            n=1,
            response_format="b64_json",
        )
    except RateLimitError:
        logger.warning("[IMG/DALL-E 3] Hız sınırı aşıldı, 15s bekleniyor...")
        time.sleep(15)
        response = client.images.generate(
            model="dall-e-3",
            prompt=enhanced_prompt[:4000],
            size=DALLE_SIZE,          # type: ignore[arg-type]
            quality="hd",
            n=1,
            response_format="b64_json",
        )
    except APIError as e:
        raise RuntimeError(f"DALL-E 3 API hatası: {e}") from e

    b64 = response.data[0].b64_json
    if not b64:
        raise RuntimeError("DALL-E 3 boş görsel döndürdü.")

    _save_as_png(base64.b64decode(b64), out_path)
    logger.success(f"[IMG/DALL-E 3] Sahne {scene_id} → {out_path.name}")


# ── HuggingFace Diffusers ───────────────────────────────────────────────────

def _generate_huggingface(scene_id: int, prompt: str, out_path: Path) -> None:
    """HuggingFace Diffusers (SDXL) ile yerel GPU üzerinde görsel üretir."""
    try:
        import torch
        from diffusers import StableDiffusionXLPipeline
    except ImportError as e:
        raise RuntimeError(
            "HuggingFace Diffusers veya PyTorch yüklü değil. "
            "pip install diffusers transformers accelerate torch"
        ) from e

    hf_token = os.getenv("HUGGINGFACE_TOKEN", "") or None
    device   = "cuda" if torch.cuda.is_available() else "cpu"
    dtype    = torch.float16 if device == "cuda" else torch.float32

    logger.info(f"[IMG/HuggingFace] Sahne {scene_id} üretiliyor (device: {device})...")

    try:
        pipe = StableDiffusionXLPipeline.from_pretrained(
            HF_MODEL,
            torch_dtype=dtype,
            use_auth_token=hf_token,
        ).to(device)

        result = pipe(
            prompt=prompt,
            negative_prompt="blurry, low quality, watermark, text, nsfw",
            width=TARGET_WIDTH,
            height=TARGET_HEIGHT,
            num_inference_steps=30,
            guidance_scale=7.5,
        )
    except Exception as e:
        raise RuntimeError(f"HuggingFace Diffusers hatası: {e}") from e

    img: Image.Image = result.images[0]
    img.save(str(out_path), format="PNG")
    logger.success(f"[IMG/HuggingFace] Sahne {scene_id} → {out_path.name}")


# ── Yardımcı ──────────────────────────────────────────────────────────────

def _save_as_png(image_bytes: bytes, out_path: Path) -> None:
    """Ham baytları Pillow üzerinden PNG olarak kaydeder."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img.save(str(out_path), format="PNG")
