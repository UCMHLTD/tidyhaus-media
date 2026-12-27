"""'mirror' mode: a spoken monologue where every key word gets its own picture.

Kinetic-typography edit in a red / ink / off-white palette. The plan gives a script and a list
of scenes; each scene starts on its trigger word (matched in the voice's word timings) and lasts
until the next one. Layouts:
  circle - off-white page, small line on top, big word, greyscale photo in a red-ringed circle
  red    - red page, white type, photo in a white circle
  dark   - near-black page, greyscale photo faded in behind, white type with red accent
  type   - type only (light page), for punch words
Photos come from the Pixabay image API (same PIXABAY_API_KEY as the footage search).
"""
import math, os, re, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance, ImageFilter

W, H, FPS = 1080, 1920, 30
HERE = os.path.dirname(os.path.abspath(__file__))
BLACK = os.path.join(HERE, "fonts", "InterDisplay-Black.otf")
BOLD = os.path.join(HERE, "fonts", "InterDisplay-Bold.otf")
RED, INK, PAPER, WHITE = (214, 32, 39), (18, 18, 20), (238, 235, 229), (255, 255, 255)


def font(p, s): return ImageFont.truetype(p, int(s))
def clamp(p): return min(max(p, 0.0), 1.0)
def ease_out(p): return 1 - (1 - clamp(p)) ** 3


def ease_back(p):
    p = clamp(p); c1 = 1.70158; c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def norm(w): return re.sub(r"[^\w']", "", w).lower()


# ------------------------------------------------------------------ photos
def fetch_photo(query, dest, http, offline=False):
    if os.path.exists(dest): return dest
    if offline or not query:
        g = np.linspace(60, 200, 900).astype(np.uint8)
        Image.fromarray(np.tile(g, (900, 1))).convert("RGB").save(dest); return dest
    r = http().get("https://pixabay.com/api/", timeout=60,
                   params={"key": os.environ["PIXABAY_API_KEY"], "q": query[:100], "image_type": "photo",
                           "safesearch": "true", "order": "popular", "per_page": 10})
    r.raise_for_status()
    hits = r.json().get("hits", [])
    if not hits: raise RuntimeError(f"no photo for {query!r}")
    h = hits[0]
    img = http().get(h.get("largeImageURL") or h["webformatURL"], timeout=60)
    img.raise_for_status()
    open(dest, "wb").write(img.content)
    return dest


def grey(img, contrast=1.35):
    g = ImageOps.grayscale(img.convert("RGB"))
    g = ImageOps.autocontrast(g, cutoff=1)
    return ImageEnhance.Contrast(g).enhance(contrast).convert("RGB")


def circle_photo(path, d):
    img = ImageOps.fit(grey(Image.open(path)), (d, d), Image.LANCZOS, centering=(0.5, 0.45))
    m = Image.new("L", (d, d), 0); ImageDraw.Draw(m).ellipse([0, 0, d - 1, d - 1], fill=255)
    out = Image.new("RGBA", (d, d), (0, 0, 0, 0)); out.paste(img, (0, 0), m)
    return out


# ------------------------------------------------------------------ type
def fit_lines(text, fp, maxw, start, minsize=60):
    d = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    size = start
    while size > minsize:
        f = font(fp, size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=f) <= maxw: cur = t
            else: lines.append(cur); cur = w
        lines.append(cur)
        if all(d.textlength(l, font=f) <= maxw for l in lines) and len(lines) <= 3: return f, lines, size
        size -= 8
    return font(fp, minsize), [text], minsize


def type_tile(text, fp, maxw, start, fill, accent=None):
    """Transparent tile. Words wrapped in *stars* get the accent colour."""
    plain = text.replace("*", "")
    f, lines, size = fit_lines(plain, fp, maxw, start)
    lh = int(size * 1.02)
    tile = Image.new("RGBA", (maxw + 40, lh * len(lines) + int(size * 0.35)), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    hot = {norm(w) for w in re.findall(r"\*([^*]+)\*", text) for w in w.split()}
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f); x = (tile.width - tw) / 2; y = i * lh
        for w in ln.split(" "):
            col = accent if (accent and norm(w) in hot) else fill
            d.text((x, y), w, font=f, fill=col)
            x += d.textlength(w + " ", font=f)
    return tile


def paste(base, tile, cx, cy, s=1.0, alpha=1.0):
    if s <= 0.02 or alpha <= 0.02: return
    t = tile
    if abs(s - 1) > 0.004:
        t = tile.resize((max(1, int(tile.width * s)), max(1, int(tile.height * s))), Image.BILINEAR)
    if alpha < 0.995:
        t = t.copy(); t.putalpha(t.getchannel("A").point(lambda v: int(v * alpha)))
    base.alpha_composite(t, (int(cx - t.width / 2), int(cy - t.height / 2)))


# ------------------------------------------------------------------ scenes
class Scene:
    def __init__(self, sc, photo):
        self.layout = sc.get("layout", "circle")
        self.small, self.big = sc.get("small", ""), sc.get("big", "")
        L = self.layout
        self.bg = {"circle": PAPER, "red": RED, "dark": INK, "type": PAPER}[L]
        ink = INK if L in ("circle", "type") else WHITE
        accent = RED if L in ("circle", "type", "dark") else INK
        self.small_t = type_tile(self.small, BOLD, 900, 72, ink) if self.small else None
        self.big_t = type_tile(self.big, BLACK, 940, 230 if L in ("type", "dark") else 150, ink, accent)
        self.photo = None
        if photo and L in ("circle", "red"):
            self.photo = circle_photo(photo, 760)
            ring = Image.new("RGBA", (860, 860), (0, 0, 0, 0))
            ImageDraw.Draw(ring).ellipse([0, 0, 859, 859], fill=RED if L == "circle" else WHITE)
            self.ring = ring
        if photo and L == "dark":
            img = ImageOps.fit(grey(Image.open(photo), 1.2), (W, H), Image.LANCZOS)
            self.full = ImageEnhance.Brightness(img.filter(ImageFilter.GaussianBlur(6))).enhance(0.3).convert("RGBA")

    def _layout(self):
        """Stack small line, big words and circle; centre the stack in TikTok's safe area."""
        gap = 34
        hs = self.small_t.height if self.small_t else 0
        hb = self.big_t.height
        hc = 860 if self.photo is not None else 0
        total = hs + (gap if hs else 0) + hb + (gap + 20 if hc else 0) + hc
        top = 260 + max(0, (1640 - 260 - total) / 2)
        self.ys = top + hs / 2
        self.yb = top + hs + (gap if hs else 0) + hb / 2
        self.yc = top + hs + (gap if hs else 0) + hb + gap + 20 + hc / 2

    def frame(self, t, dur):
        if not hasattr(self, "yb"): self._layout()
        im = Image.new("RGBA", (W, H), self.bg + (255,))
        pin = ease_out(t / 0.35)                 # entrance
        drift = t / max(dur, 0.1)                # slow push-in across the scene
        if self.layout == "dark" and getattr(self, "full", None) is not None:
            s = 1.0 + 0.06 * drift
            f = self.full.resize((int(W * s), int(H * s)), Image.BILINEAR)
            f.putalpha(int(255 * pin))
            im.alpha_composite(f, (int((W - f.width) / 2), int((H - f.height) / 2)))
        if self.photo is not None:
            paste(im, self.ring, W / 2, self.yc, 0.6 + 0.4 * ease_back(t / 0.45))
            paste(im, self.photo, W / 2, self.yc, (0.6 + 0.4 * ease_back((t - 0.06) / 0.45)) * (1 + 0.04 * drift))
        if self.small_t:
            paste(im, self.small_t, W / 2, self.ys + 30 * (1 - pin), 1.0, pin)
        pb = (t - 0.08) / 0.32
        paste(im, self.big_t, W / 2, self.yb, 0.82 + 0.18 * ease_back(pb), clamp(pb * 2))
        return im


def end_tile(text):
    im = Image.new("RGBA", (W, H), INK + (255,))
    t = type_tile(text, BLACK, 900, 120, WHITE, RED)
    paste(im, t, W / 2, H / 2)
    return im


# ------------------------------------------------------------------ audio
def pad_bed(path, dur):
    """Soft sustained piano-ish pad for spoken pieces (quieter than the game bed)."""
    import wave
    sr = 44100; n = int(sr * dur); t = np.arange(n) / sr
    chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [261.63, 329.63, 392.0], [196.0, 246.94, 293.66]]
    out = np.zeros(n); bar = 3.2
    for b in range(int(dur / bar) + 1):
        i0 = int(b * bar * sr)
        if i0 >= n: break
        L = min(int(sr * bar * 1.4), n - i0); tt = np.arange(L) / sr
        env = np.minimum(tt / 0.6, 1) * np.exp(-tt * 0.7)
        for f0 in chords[b % 4]:
            out[i0:i0 + L] += env * (np.sin(2 * math.pi * f0 * tt) + 0.3 * np.sin(4 * math.pi * f0 * tt))
    out *= np.minimum(1, np.minimum(t / 1.0, (dur - t) / 1.5))
    out = out / max(1e-9, np.abs(out).max()) * 0.5
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((out * 32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ main
def mirror_video(plan, wd, voice, media_duration, http, out_mp4, offline=False):
    vo = os.path.join(wd, "vo.mp3")
    words = voice(plan["script"], vo)
    vdur = media_duration(vo)
    # place scenes on their trigger words, in order
    starts, wi = [], 0
    for sc in plan["scenes"]:
        trig = norm(sc["at"]); found = None
        for j in range(wi, len(words)):
            if norm(words[j][0]) == trig: found = j; break
        if found is None: raise RuntimeError(f"trigger word not found in order: {sc['at']!r}")
        starts.append(max(0.0, words[found][1] - 0.06)); wi = found + 1
    starts[0] = 0.0
    end_card = plan.get("end_text")
    tail = 1.6 if end_card else 0.6
    total = vdur + tail
    scenes = []
    for k, sc in enumerate(plan["scenes"]):
        photo = None
        if sc.get("query") and sc.get("layout", "circle") in ("circle", "red", "dark"):
            photo = fetch_photo(sc["query"], os.path.join(wd, f"ph{k}.jpg"), http, offline)
        scenes.append(Scene(sc, photo))
    ends = starts[1:] + [vdur + 0.25]
    endim = end_tile(end_card) if end_card else None

    bed = os.path.join(wd, "pad.wav"); pad_bed(bed, total + 1)
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", vo, "-i", bed, "-filter_complex",
           "[1:a]apad[v];[2:a]volume=0.16[b];[v][b]amix=inputs=2:duration=longest:normalize=0[a]",
           "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_mp4]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nf = int(total * FPS); k = 0
    for i in range(nf):
        t = i / FPS
        if endim is not None and t >= ends[-1]:
            fr = endim
        else:
            while k + 1 < len(starts) and t >= starts[k + 1]: k += 1
            fr = scenes[k].frame(t - starts[k], ends[k] - starts[k])
            if 0 < t - starts[k] < 0.05 and k > 0:  # one-frame flash on the cut
                fr = Image.blend(fr.convert("RGB"), Image.new("RGB", (W, H), WHITE), 0.35).convert("RGBA")
        p.stdin.write(fr.convert("RGB").tobytes())
    p.stdin.close(); p.wait()
    if p.returncode: raise RuntimeError("ffmpeg failed in mirror render")
    return total
