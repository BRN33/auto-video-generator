"""
main.py
───────
Uygulamanın giriş noktası. İki mod destekler:

  1. CLI modu  : `python main.py --text "hikayem" --title "Kısa Video"`
  2. Streamlit : `streamlit run main.py`
     Streamlit ortamında olduğu otomatik algılanır.

Tam pipeline akışı:
  Metin
    → GPT-4o: Sahnelere böl (script_processor)
    → OpenAI TTS / ElevenLabs: Her sahne için ses üret (audio_generator)
    → Stability AI / DALL-E 3: Her sahne için görsel üret (image_generator)
    → FFmpeg: Görsel + ses → sahne klibi, birleştir (video_editor)
    → Whisper API: Kelime bazlı altyazı transkripsiyonu (video_editor)
    → FFmpeg: ASS altyazı yak → final_video.mp4 (video_editor)
    → YouTube / Instagram: Yayınla (publisher) [opsiyonel]
"""

from __future__ import annotations
import sys
from pathlib import Path

# ── Ortam algılama ─────────────────────────────────────────────────────────
_IS_STREAMLIT = "streamlit" in sys.modules or any("streamlit" in a for a in sys.argv)


def run_full_pipeline(
    text: str,
    title: str = "Kısa Video",
    max_scenes: int = 8,
    output_name: str = "final_video.mp4",
    skip_subtitles: bool = False,
    publish_youtube: bool = False,
    publish_instagram: bool = False,
) -> Path:
    """
    Uçtan uca pipeline: Ham metin → yayına hazır video dosyası.

    Parameters
    ----------
    text : str
        İşlenecek ham metin.
    title : str
        Video başlığı.
    max_scenes : int
        Maksimum sahne sayısı.
    output_name : str
        Çıktı dosya adı (output/ klasörüne kaydedilir).
    skip_subtitles : bool
        True ise Whisper + altyazı adımı atlanır (hızlı test modu).
    publish_youtube : bool
        True ise video YouTube Shorts'a yüklenir.
    publish_instagram : bool
        True ise video Instagram Reels'a yüklenir.

    Returns
    -------
    Path
        Kaydedilen final video dosyasının tam yolu.
    """
    from utils.logger import setup_logger
    from services.pipeline import run_core_pipeline
    from services.video_editor import render_video
    from services.sharing_service import share_video

    setup_logger(log_dir=Path("logs"))

    # ── Adım 1-3: Metin → Sahneler → Ses + Görsel ─────────────────────────
    pipeline_result = run_core_pipeline(
        text=text,
        title=title,
        max_scenes=max_scenes,
    )

    # ── Adım 4-5: Video birleştirme + Altyazı ─────────────────────────────
    video_path = render_video(
        pipeline_result=pipeline_result,
        output_name=output_name,
        skip_subtitles=skip_subtitles,
    )

    # ── Adım 6: Yayınlama (opsiyonel) ─────────────────────────────────────
    if publish_youtube or publish_instagram:
        share_video(
            video_path=video_path,
            title=title,
            hashtags=["shorts", "keşfet", "viral"],
            youtube=publish_youtube,
            instagram=publish_instagram,
        )

    return video_path


# ── CLI Modu ────────────────────────────────────────────────────────────────

def _cli() -> None:
    import click

    @click.command()
    @click.option("--text",     "-t", required=True,
                  help="İşlenecek metin (string) veya .txt dosya yolu")
    @click.option("--title",    "-T", default="Kısa Video",
                  help="Video başlığı (varsayılan: 'Kısa Video')")
    @click.option("--scenes",   "-s", default=8, type=int,
                  help="Maksimum sahne sayısı (varsayılan: 8)")
    @click.option("--output",   "-o", default="final_video.mp4",
                  help="Çıktı dosya adı (varsayılan: final_video.mp4)")
    @click.option("--no-subs",  is_flag=True,
                  help="Altyazı adımını atla (hızlı test modu)")
    @click.option("--youtube",  is_flag=True,
                  help="YouTube Shorts'a yükle")
    @click.option("--instagram",is_flag=True,
                  help="Instagram Reels'a yükle")
    def cli(
        text: str, title: str, scenes: int, output: str,
        no_subs: bool, youtube: bool, instagram: bool,
    ) -> None:
        """Metinden otomatik dikey kısa video (Shorts/Reels) üretir."""
        # .txt dosya yolu verilmişse oku
        p = Path(text)
        if p.exists() and p.suffix == ".txt":
            text = p.read_text(encoding="utf-8").strip()
            click.echo(f"📄 Dosya okundu: {p} ({len(text)} karakter)")

        video_path = run_full_pipeline(
            text=text,
            title=title,
            max_scenes=scenes,
            output_name=output,
            skip_subtitles=no_subs,
            publish_youtube=youtube,
            publish_instagram=instagram,
        )
        click.echo(f"\n✅ Video hazır: {video_path}")

    cli()


# ── Streamlit Modu ──────────────────────────────────────────────────────────

def _streamlit_app() -> None:
    import streamlit as st

    st.set_page_config(
        page_title="Kısa Video Üretici",
        page_icon="🎬",
        layout="centered",
    )

    st.title("🎬 Metinden Kısa Video Üretici")
    st.caption(
        "Bir hikaye yaz → GPT-4o sahnelere böler → "
        "AI ses + görsel üretir → FFmpeg video oluşturur → indir veya paylaş."
    )

    with st.form("pipeline_form"):
        text = st.text_area(
            "📝 Metin veya Hikaye",
            height=220,
            placeholder="Buraya hikayeni veya metnini yaz...",
        )
        title = st.text_input("Başlık", value="Kısa Video")

        col1, col2 = st.columns(2)
        with col1:
            max_scenes = st.slider("Maks. Sahne Sayısı", 3, 10, 6)
        with col2:
            output_name = st.text_input("Dosya Adı", value="final_video.mp4")

        col3, col4, col5 = st.columns(3)
        with col3:
            skip_subs = st.checkbox("Altyazısız (hızlı)")
        with col4:
            pub_yt = st.checkbox("YouTube'a Yükle")
        with col5:
            pub_ig = st.checkbox("Instagram'a Yükle")

        submitted = st.form_submit_button("🚀 Videoyu Oluştur", use_container_width=True)

    if submitted:
        if not text.strip():
            st.error("⚠️ Lütfen bir metin girin.")
            st.stop()

        progress = st.progress(0, text="Pipeline başlatılıyor...")

        steps = [
            (15,  "GPT-4o ile sahneler bölünüyor..."),
            (35,  "TTS ile sesler üretiliyor..."),
            (55,  "AI görseller üretiliyor..."),
            (75,  "Sahne klipleri oluşturuluyor..."),
            (90,  "Whisper altyazılar işleniyor..."),
            (100, "Video derleniyor..."),
        ]

        import threading

        result_container: dict = {}
        error_container:  dict = {}

        def _run() -> None:
            try:
                path = run_full_pipeline(
                    text=text,
                    title=title,
                    max_scenes=max_scenes,
                    output_name=output_name,
                    skip_subtitles=skip_subs,
                    publish_youtube=pub_yt,
                    publish_instagram=pub_ig,
                )
                result_container["path"] = path
            except Exception as exc:
                error_container["err"] = exc

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()

        for pct, label in steps:
            thread.join(timeout=0)
            if not thread.is_alive():
                break
            progress.progress(pct, text=label)
            thread.join(timeout=30)

        thread.join()
        progress.progress(100, text="Tamamlandı!")

        if "err" in error_container:
            st.error(f"❌ Hata oluştu: {error_container['err']}")
            raise error_container["err"]

        video_path: Path = result_container["path"]
        st.success("✅ Video hazır!")

        video_bytes = video_path.read_bytes()
        st.video(video_bytes)
        st.download_button(
            label="⬇️ Videoyu İndir",
            data=video_bytes,
            file_name=video_path.name,
            mime="video/mp4",
            use_container_width=True,
        )

        st.info(
            f"📁 Sunucu yolu: `{video_path}`  |  "
            f"📦 Boyut: {video_path.stat().st_size / 1_048_576:.1f} MB"
        )


# ── Giriş Noktası ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    if _IS_STREAMLIT:
        _streamlit_app()
    else:
        _cli()
