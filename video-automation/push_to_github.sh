#!/bin/bash
# ─────────────────────────────────────────────────────────────
# push_to_github.sh
# GitHub'a ilk push için bu betiği Shell sekmesinde çalıştır:
#   cd video-automation && bash push_to_github.sh
# ─────────────────────────────────────────────────────────────

set -e   # hata olursa dur

REPO_NAME="auto-video-generator"

echo ""
echo "🔐 Adım 1/3 — GitHub kimlik doğrulaması"
echo "─────────────────────────────────────────"
gh auth status 2>/dev/null || gh auth login

echo ""
echo "📦 Adım 2/3 — Git commit"
echo "─────────────────────────────────────────"
git add -A
git status --short
git commit -m "feat: initial commit — automated Shorts/Reels video pipeline

- GPT-4o structured outputs for scene splitting
- OpenAI TTS + ElevenLabs audio generation
- Stability AI + DALL-E 3 image generation
- FFmpeg video composer with ASS subtitles (Whisper API)
- YouTube Data API v3 + Instagram Meta Graph API publishing
- CLI (Rich terminal) + Streamlit web interface"

echo ""
echo "🚀 Adım 3/3 — GitHub'a push"
echo "─────────────────────────────────────────"
gh repo create "$REPO_NAME" \
  --public \
  --source=. \
  --remote=origin \
  --push \
  --description "Metinden otomatik Shorts/Reels video üretici: GPT-4o + TTS + Stability AI + FFmpeg + Whisper"

echo ""
echo "✅ Tamamlandı!"
echo "   Repo: https://github.com/$(gh api user --jq .login)/$REPO_NAME"
