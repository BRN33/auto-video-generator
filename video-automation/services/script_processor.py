"""
services/script_processor.py
─────────────────────────────
Görevi: Kullanıcıdan gelen uzun metni GPT-4o Structured Outputs kullanarak
        5-10 saniyelik mantıklı sahnelere böler.

Çıktı formatı (kesinlikle JSON Schema'ya uyar):
{
  "scenes": [
    {
      "scene_id": 1,
      "voiceover_text": "Türkçe seslendirilecek metin",
      "visual_prompt": "Highly detailed, 9:16 vertical image prompt..."
    },
    ...
  ]
}

Kullanım:
    from services.script_processor import process_script
    result = process_script("Uzun hikaye metni...")
    for scene in result["scenes"]:
        print(scene["scene_id"], scene["voiceover_text"])
"""

from __future__ import annotations

import json
import os
from typing import TypedDict

from pathlib import Path as _Path
from dotenv import load_dotenv
from openai import OpenAI
from openai import APIError, RateLimitError, APITimeoutError
from loguru import logger

load_dotenv(_Path(__file__).parent.parent / ".env", override=True)

# ── OpenAI JSON Schema (Structured Outputs) ────────────────────────────────

_SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "description": "Videodaki sahnelerin sıralı listesi",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {
                        "type": "integer",
                        "description": "Sahne numarası (1'den başlar)"
                    },
                    "voiceover_text": {
                        "type": "string",
                        "description": "Bu sahne için Türkçe seslendirme metni (5-10 saniyelik)"
                    },
                    "visual_prompt": {
                        "type": "string",
                        "description": (
                            "İngilizce, yüksek detaylı Stable Diffusion görsel açıklaması. "
                            "Dikey 9:16 portre formatına uygun, sinematik, atmosferik."
                        )
                    }
                },
                "required": ["scene_id", "voiceover_text", "visual_prompt"],
                "additionalProperties": False
            }
        }
    },
    "required": ["scenes"],
    "additionalProperties": False
}

_SYSTEM_PROMPT = """\
Sen profesyonel bir kısa video (Shorts/Reels) senaristi olarak görev yapıyorsun.
Kullanıcının verdiği metni dikey format kısa videolar için sahnelere böl.

Kurallar:
- Her sahne 5-10 saniyelik seslendirme içermelidir (yaklaşık 15-30 kelime).
- voiceover_text Türkçe, akıcı ve dinleyici dostu olmalı.
- visual_prompt İngilizce ve Stable Diffusion için optimize edilmiş olmalı.
  Format: "Cinematic, 9:16 vertical portrait, [sahne içeriği], 
  ultra-detailed, dramatic lighting, photorealistic, --ar 9:16"
- Sahneler hikayenin doğal akışını korumalı; kopukluk olmamalı.
- Minimum 3, maksimum 10 sahne üret.
"""


# ── TypedDict tanımları ────────────────────────────────────────────────────

class Scene(TypedDict):
    scene_id: int
    voiceover_text: str
    visual_prompt: str


class ScriptResult(TypedDict):
    scenes: list[Scene]


# ── Ana Fonksiyon ──────────────────────────────────────────────────────────

def process_script(text: str, max_scenes: int = 8) -> ScriptResult:
    """
    Uzun metni GPT-4o Structured Outputs ile sahnelere böler.

    Parameters
    ----------
    text : str
        İşlenecek ham metin (hikaye, makale, özet vb.)
    max_scenes : int
        Üretilecek maksimum sahne sayısı (varsayılan: 8)

    Returns
    -------
    ScriptResult
        {"scenes": [{"scene_id": int, "voiceover_text": str, "visual_prompt": str}, ...]}

    Raises
    ------
    ValueError
        Metin boşsa veya çok kısaysa.
    RuntimeError
        OpenAI API hatası oluşursa ve yeniden deneme başarısız olursa.
    """
    text = text.strip()
    if not text:
        raise ValueError("İşlenecek metin boş olamaz.")
    if len(text) < 20:
        raise ValueError(f"Metin çok kısa ({len(text)} karakter). En az 20 karakter gerekli.")

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY ortam değişkeni ayarlanmamış. .env dosyasını kontrol edin.")

    client = OpenAI(api_key=api_key)

    logger.info(f"[ScriptProcessor] Metin işleniyor ({len(text)} karakter, max {max_scenes} sahne)...")

    user_message = (
        f"Aşağıdaki metni en fazla {max_scenes} sahneye böl:\n\n{text}"
    )

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": user_message},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "video_scenes",
                    "strict": True,
                    "schema": _SCENE_SCHEMA,
                },
            },
            temperature=0.7,
            max_tokens=4096,
        )

    except RateLimitError as e:
        raise RuntimeError(
            "OpenAI API hız sınırına ulaşıldı. Birkaç saniye bekleyip tekrar dene."
        ) from e
    except APITimeoutError as e:
        raise RuntimeError(
            "OpenAI API isteği zaman aşımına uğradı. İnternet bağlantını kontrol et."
        ) from e
    except APIError as e:
        raise RuntimeError(f"OpenAI API hatası: {e}") from e

    raw_content = response.choices[0].message.content
    if not raw_content:
        raise RuntimeError("GPT-4o boş yanıt döndürdü.")

    try:
        result: ScriptResult = json.loads(raw_content)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"GPT-4o geçersiz JSON döndürdü: {e}\nHam yanıt: {raw_content[:300]}") from e

    scenes = result.get("scenes", [])
    if not scenes:
        raise RuntimeError("GPT-4o hiç sahne üretmedi. Metni veya system prompt'u kontrol et.")

    logger.success(f"[ScriptProcessor] {len(scenes)} sahne üretildi.")
    _log_scenes_summary(scenes)

    return result


def _log_scenes_summary(scenes: list[Scene]) -> None:
    """Üretilen sahneleri özetle terminale yaz."""
    for s in scenes:
        preview = s["voiceover_text"][:60] + ("..." if len(s["voiceover_text"]) > 60 else "")
        logger.debug(f"  Sahne {s['scene_id']:2d}: {preview}")
