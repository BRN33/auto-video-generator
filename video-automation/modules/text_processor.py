"""
text_processor.py
─────────────────
Görevi: Kullanıcıdan gelen ham metni (hikaye, makale vb.) alır;
        OpenAI GPT ile sahnelere böler, her sahne için görsel
        prompt ve TTS metni üretir.

Giriş : Ham metin (str)
Çıkış : List[Scene] — her sahne bir dataclass nesnesidir
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List

import json
from openai import OpenAI
from loguru import logger

from config import OPENAI_API_KEY

_client = OpenAI(api_key=OPENAI_API_KEY)


@dataclass
class Scene:
    index: int
    narration: str          # TTS'e gönderilecek seslendirme metni
    image_prompt: str       # Görsel üretim için İngilizce prompt
    duration_hint: float = 5.0  # Tahmini süre (saniye); TTS sonrası güncellenir


def split_into_scenes(text: str, max_scenes: int = 10) -> List[Scene]:
    """
    Ham metni GPT ile anlamlı sahnelere böler.

    Returns
    -------
    List[Scene]
    """
    logger.info(f"Metin sahnelere bölünüyor (max {max_scenes} sahne)...")

    system_prompt = (
        "Sen bir kısa video senaristi olarak görev yapıyorsun. "
        "Verilen metni dikey kısa video (Shorts/Reels) formatına uygun sahnelere böl. "
        f"En fazla {max_scenes} sahne oluştur. "
        "Her sahne için:\n"
        "  1. 'narration': Türkçe seslendirme metni (kısa, 1-3 cümle)\n"
        "  2. 'image_prompt': İngilizce, detaylı Stable Diffusion görsel açıklaması "
        "     (dikey/portrait formatına uygun, sinematik, 9:16 oran)\n"
        "Yanıtı SADECE geçerli JSON dizisi olarak ver: "
        '[{"narration": "...", "image_prompt": "..."}, ...]'
    )

    response = _client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": text},
        ],
        response_format={"type": "json_object"},
        temperature=0.7,
    )

    raw = response.choices[0].message.content
    data = json.loads(raw)

    # GPT bazen {"scenes": [...]} formatında dönebilir
    scenes_data: list = data if isinstance(data, list) else data.get("scenes", [])

    scenes = [
        Scene(
            index=i,
            narration=s["narration"],
            image_prompt=s["image_prompt"],
        )
        for i, s in enumerate(scenes_data)
    ]

    logger.success(f"{len(scenes)} sahne oluşturuldu.")
    return scenes
