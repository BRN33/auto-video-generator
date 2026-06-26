"""
image_generator.py
──────────────────
Görevi: Her sahne için Stability AI veya HuggingFace Diffusers kullanarak
        dikey (portrait 9:16) görsel üretir.

Giriş : Scene nesnesi, provider seçimi
Çıkış : Path — üretilen görsel dosyasının yolu

Config'deki image_cfg.provider değerine göre otomatik yönlendirme yapar.
"""

from __future__ import annotations
from pathlib import Path

from loguru import logger
from PIL import Image

from config import (
    STABILITY_API_KEY, HUGGINGFACE_TOKEN,
    TEMP_DIR, image_cfg,
)
from modules.text_processor import Scene


def generate_image(scene: Scene) -> Path:
    """
    Config'e göre doğru provider'ı çağırır.

    Returns
    -------
    Path
        Kaydedilen PNG görselinin tam yolu.
    """
    out_path = TEMP_DIR / f"scene_{scene.index:02d}_image.png"

    if out_path.exists():
        logger.debug(f"[IMG] Sahne {scene.index} görseli zaten var, atlanıyor.")
        return out_path

    if image_cfg.provider == "stability":
        return _generate_stability(scene, out_path)
    elif image_cfg.provider == "huggingface":
        return _generate_huggingface(scene, out_path)
    else:
        raise ValueError(f"Bilinmeyen görsel üretici: {image_cfg.provider}")


# ── Stability AI ────────────────────────────────────────────────────────────

def _generate_stability(scene: Scene, out_path: Path) -> Path:
    import stability_sdk.interfaces.gooseai.generation.generation_pb2 as generation
    from stability_sdk import client as stability_client

    logger.info(f"[IMG/Stability] Sahne {scene.index} görseli üretiliyor...")

    stability = stability_client.StabilityInference(
        key=STABILITY_API_KEY,
        verbose=False,
    )

    answers = stability.generate(
        prompt=scene.image_prompt,
        width=image_cfg.width,
        height=image_cfg.height,
        steps=image_cfg.steps,
        cfg_scale=image_cfg.cfg_scale,
        style_preset=image_cfg.style_preset,
    )

    for answer in answers:
        for artifact in answer.artifacts:
            if artifact.type == generation.ARTIFACT_IMAGE:
                import io
                img = Image.open(io.BytesIO(artifact.binary))
                img.save(str(out_path))
                logger.success(f"[IMG/Stability] Sahne {scene.index} → {out_path.name}")
                return out_path

    raise RuntimeError(f"Sahne {scene.index} için Stability AI görsel üretemedi.")


# ── HuggingFace Diffusers ───────────────────────────────────────────────────

def _generate_huggingface(scene: Scene, out_path: Path) -> Path:
    import torch
    from diffusers import StableDiffusionXLPipeline

    logger.info(f"[IMG/HuggingFace] Sahne {scene.index} görseli üretiliyor...")

    pipe = StableDiffusionXLPipeline.from_pretrained(
        image_cfg.model,
        torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
        use_auth_token=HUGGINGFACE_TOKEN,
    )

    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipe = pipe.to(device)

    result = pipe(
        prompt=scene.image_prompt,
        width=image_cfg.width,
        height=image_cfg.height,
        num_inference_steps=image_cfg.steps,
        guidance_scale=image_cfg.cfg_scale,
    )

    result.images[0].save(str(out_path))
    logger.success(f"[IMG/HuggingFace] Sahne {scene.index} → {out_path.name}")
    return out_path
