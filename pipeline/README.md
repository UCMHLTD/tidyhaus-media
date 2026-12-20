# TidyHaus video pipeline
Add a plan to `plans/NNN-slug.json` and push. GitHub Actions (render.yml) then:
ElevenLabs voiceover -> Pixabay (or Pexels) real footage per beat -> GPT-6.3 Astra picks clips ->
ffmpeg render (1080x1920, word captions, music bed) -> Astra scores it (re-cut once if < 7) ->
commits `videos/<slug>.mp4`, `-strip.jpg`, `-cover.jpg` and `results/<slug>.json` (score, caption, credits).

Plan format: id, slug, title, beats[{text, queries[2]}] (6-8 beats, ~25-35 s spoken), caption, product.
Secrets: PIXABAY_API_KEY, ELEVENLABS_API_KEY, OPENAI_API_KEY. Local test: `OFFLINE=1 python3 pipeline/make_video.py`.
