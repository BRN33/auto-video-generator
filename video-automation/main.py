"""
main.py
───────
Uygulamanın giriş noktası. İki mod destekler:

  1. CLI modu  : `python main.py --text "hikayem" --title "Kısa Video"`
  2. Streamlit : `streamlit run main.py`
     Streamlit ortamında olduğu otomatik algılanır.

Pipeline akışı:
  Metin → Sahne bölme → TTS → Görsel → Altyazı → Video → Yayın
"""

from __future__ import annotations
import sys
from pathlib import Path

# ── Ortam algılama ─────────────────────────────────────────────────────────
_IS_STREAMLIT = "streamlit" in sys.modules or any("streamlit" in a for a in sys.argv)


def run_pipeline(
    text: str,
    title: str,
    publish_youtube: bool = False,
    publish_instagram: bool = False,
    max_scenes: int = 8,
    clean_temp: bool = True,
) -> Path:
    """
    Tam pipeline: metin → video dosyası.

    Returns
    -------
    Path
        Çıktı video dosyasının tam yolu.
    """
    from utils.logger import setup_logger
    from utils.file_utils import clear_temp, unique_output_name
    from modules.text_processor import split_into_scenes
    from modules.tts import generate_audio, get_audio_duration
    from modules.image_generator import generate_image
    from modules.subtitle_generator import transcribe_audio
    from modules.video_composer import compose_scene_clip, merge_and_export
    from modules.publisher import publish

    setup_logger(log_dir=Path("logs"))

    # 1. Sahnelere böl
    scenes = split_into_scenes(text, max_scenes=max_scenes)

    scene_clips = []
    for scene in scenes:
        # 2. TTS: seslendirme
        audio_path = generate_audio(scene)

        # 3. Görsel üret
        image_path = generate_image(scene)

        # 4. Altyazı çıkar
        subtitles = transcribe_audio(audio_path, scene.index)

        # 5. Sahne klibi birleştir
        clip = compose_scene_clip(scene, image_path, audio_path, subtitles)
        scene_clips.append(clip)

    # 6. Tüm sahneleri tek videoya birleştir ve dışa aktar
    out_name  = unique_output_name(base="video")
    video_path = merge_and_export(scene_clips, output_name=out_name)

    # 7. Yayınla (isteğe bağlı)
    if publish_youtube or publish_instagram:
        publish(
            video_path=video_path,
            title=title,
            hashtags=["shorts", "keşfet", "viral"],
            youtube=publish_youtube,
            instagram=publish_instagram,
        )

    if clean_temp:
        clear_temp()

    return video_path


# ── CLI Modu ────────────────────────────────────────────────────────────────

def _cli() -> None:
    import click

    @click.command()
    @click.option("--text",  "-t", required=True,          help="İşlenecek metin veya dosya yolu")
    @click.option("--title", "-T", default="Kısa Video",   help="Video başlığı")
    @click.option("--scenes","-s", default=8, type=int,    help="Maksimum sahne sayısı")
    @click.option("--youtube",     is_flag=True,           help="YouTube'a yükle")
    @click.option("--instagram",   is_flag=True,           help="Instagram'a yükle")
    @click.option("--keep-temp",   is_flag=True,           help="Geçici dosyaları silme")
    def cli(text: str, title: str, scenes: int, youtube: bool, instagram: bool, keep_temp: bool) -> None:
        """Metinden otomatik kısa video üretir."""
        # Dosya yolu verilmişse oku
        p = Path(text)
        if p.exists() and p.is_file():
            text = p.read_text(encoding="utf-8")

        video_path = run_pipeline(
            text=text,
            title=title,
            publish_youtube=youtube,
            publish_instagram=instagram,
            max_scenes=scenes,
            clean_temp=not keep_temp,
        )
        click.echo(f"\n✅ Video hazır: {video_path}")

    cli()


# ── Streamlit Modu ──────────────────────────────────────────────────────────

def _streamlit_app() -> None:
    import streamlit as st

    st.set_page_config(page_title="Video Üretici", page_icon="🎬", layout="centered")
    st.title("🎬 Metinden Kısa Video Üretici")
    st.caption("Bir hikaye yaz, otomatik Shorts/Reels videonu oluştur.")

    with st.form("pipeline_form"):
        text  = st.text_area("📝 Metin veya Hikaye", height=200,
                             placeholder="Buraya hikayeni veya metnini yaz...")
        title = st.text_input("Başlık", value="Kısa Video")
        col1, col2 = st.columns(2)
        with col1:
            max_scenes = st.slider("Maksimum Sahne Sayısı", 3, 15, 8)
        with col2:
            clean_temp = st.checkbox("İşlem Sonrası Temizle", value=True)
        col3, col4 = st.columns(2)
        with col3:
            pub_yt = st.checkbox("YouTube'a Yükle")
        with col4:
            pub_ig = st.checkbox("Instagram'a Yükle")

        submitted = st.form_submit_button("🚀 Videoyu Oluştur", use_container_width=True)

    if submitted:
        if not text.strip():
            st.error("Lütfen bir metin girin.")
            st.stop()

        with st.spinner("Pipeline çalışıyor... (bu birkaç dakika sürebilir)"):
            try:
                video_path = run_pipeline(
                    text=text,
                    title=title,
                    publish_youtube=pub_yt,
                    publish_instagram=pub_ig,
                    max_scenes=max_scenes,
                    clean_temp=clean_temp,
                )
                st.success(f"✅ Video hazır!")
                with open(video_path, "rb") as vf:
                    st.video(vf.read())
                st.download_button(
                    "⬇️ Videoyu İndir",
                    data=open(video_path, "rb").read(),
                    file_name=video_path.name,
                    mime="video/mp4",
                )
            except Exception as e:
                st.error(f"Hata oluştu: {e}")
                raise


# ── Giriş Noktası ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    if _IS_STREAMLIT:
        _streamlit_app()
    else:
        _cli()
