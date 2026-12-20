# Rendering new TidyHaus videos
1. Append new entries to `videos.json` (next id, slug, hook, problem, product, 3 features, bg = clay|sage|dark).
2. `pip install pillow numpy --break-system-packages` then `python3 tools/render.py` (re-renders all; ~4s per video).
3. Make the Astra frame strip per new video:
   `ffmpeg -y -i videos/X.mp4 -vf "select='eq(n\,50)+eq(n\,100)+eq(n\,200)+eq(n\,280)+eq(n\,350)',scale=360:640,tile=5x1" -frames:v 1 -fps_mode vfr -q:v 3 videos/X-strip.jpg`
4. Commit + push. Public URL: https://raw.githubusercontent.com/UCMHLTD/tidyhaus-media/main/videos/<file>
