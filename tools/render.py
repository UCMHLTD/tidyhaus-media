import json, os, sys, subprocess, math, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(ROOT), "videos"); os.makedirs(OUT, exist_ok=True)
F_BOLD = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
F_MED = "/usr/share/fonts/opentype/inter/InterDisplay-Medium.otf"
F_SERIF = None
for p in ["/usr/share/fonts/truetype/google-fonts/ofl/gelasio/Gelasio[wght].ttf"]:
    if os.path.exists(p): F_SERIF = p

PAL = {
    "clay": dict(bg=(181, 101, 74), fg=(246, 239, 229), accent=(46, 42, 38), chip=(246, 239, 229), chipfg=(46, 42, 38)),
    "sage": dict(bg=(138, 154, 130), fg=(250, 246, 238), accent=(46, 42, 38), chip=(250, 246, 238), chipfg=(46, 42, 38)),
    "dark": dict(bg=(46, 42, 38), fg=(243, 237, 228), accent=(214, 140, 110), chip=(214, 140, 110), chipfg=(46, 42, 38)),
}
CREAM = (243, 237, 228)

def font(p, s): return ImageFont.truetype(p, s)

def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def base(pal, step_label=None):
    im = Image.new("RGB", (W, H), pal["bg"])
    d = ImageDraw.Draw(im)
    # arch logo + wordmark (top)
    cx, top = 120, 150
    d.rounded_rectangle([cx - 26, top, cx + 26, top + 70], radius=26, fill=pal["fg"])
    d.rectangle([cx - 26, top + 40, cx + 26, top + 70], fill=pal["fg"])
    d.rounded_rectangle([cx - 12, top + 22, cx + 12, top + 70], radius=12, fill=pal["bg"])
    d.rectangle([cx - 12, top + 46, cx + 12, top + 70], fill=pal["bg"])
    d.text((cx + 50, top + 34), "tidyhaus", font=font(F_BOLD, 52), fill=pal["fg"], anchor="lm")
    if step_label:
        f = font(F_BOLD, 34)
        tw = d.textlength(step_label, font=f)
        d.rounded_rectangle([W - 90 - tw - 40, top + 8, W - 90, top + 62], radius=27, outline=pal["fg"], width=3)
        d.text((W - 90 - tw / 2 - 20, top + 35), step_label, font=f, fill=pal["fg"], anchor="mm")
    return im, d

def big_text(d, text, pal, size=104, y_center=880, upto=None, color=None):
    f = font(F_BOLD, size)
    lines = wrap(d, text, f, W - 260)
    lh = int(size * 1.12)
    y = y_center - lh * len(lines) // 2
    shown = 0
    total_words = len(text.split())
    upto = total_words if upto is None else upto
    for ln in lines:
        x = 90
        for w in ln.split():
            if shown < upto:
                d.text((x, y), w, font=f, fill=color or pal["fg"])
            x += d.textlength(w + " ", font=f)
            shown += 1
        y += lh
    return y

def frames_for(v):
    pal = PAL[v["bg"]]
    seq = []  # (image, duration)
    # 1) hook word-by-word
    words = v["hook"].split()
    for i in range(1, len(words) + 1):
        im, d = base(pal)
        big_text(d, v["hook"], pal, upto=i)
        seq.append((im, 0.16 if i < len(words) else 1.9))
    # 2) problem
    im, d = base(pal, "THE PROBLEM")
    big_text(d, v["problem"], pal, size=92, y_center=900)
    seq.append((im, 2.4))
    # 3) fix + features chips one at a time
    for k in range(0, len(v["features"]) + 1):
        im, d = base(pal, "THE FIX")
        f = font(F_MED, 48)
        d.text((90, 560), "Meet the", font=f, fill=pal["fg"])
        yb = big_text(d, v["product"], pal, size=110, y_center=760)
        y = max(yb + 70, 980)
        cf = font(F_BOLD, 50)
        for j in range(k):
            t = "✓  " + v["features"][j] if False else v["features"][j]
            tw = d.textlength(t, font=cf)
            d.rounded_rectangle([90, y, 90 + tw + 130, y + 110], radius=55, fill=pal["chip"])
            d.ellipse([112, y + 27, 168, y + 83], fill=pal["chipfg"])
            d.line([(127, y + 56), (137, y + 66), (155, y + 45)], fill=pal["chip"], width=7)
            d.text((190, y + 55), t, font=cf, fill=pal["chipfg"], anchor="lm")
            y += 140
        seq.append((im, 0.9 if k == 0 else (1.1 if k < len(v["features"]) else 2.0)))
    # 4) CTA
    im, d = base(pal)
    big_text(d, "One home fix a day.", pal, size=120, y_center=820)
    f = font(F_MED, 56)
    d.text((90, 1010), "Follow so you don't lose this one.", font=f, fill=pal["fg"])
    seq.append((im, 2.4))
    return seq

def music(path, dur, seed):
    sr = 44100
    n = int(sr * dur)
    t = np.arange(n) / sr
    out = np.zeros(n)
    rng = np.random.default_rng(seed)
    # warm chord loop (I-vi-IV-V in C), soft plucks at 96 bpm
    chords = [[261.63, 329.63, 392.0], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66]]
    beat = 60 / 96
    for b in range(int(dur / (beat / 2)) + 1):
        st = b * beat / 2
        ch = chords[int(st / (beat * 4)) % 4]
        note = ch[[0, 1, 2, 1][b % 4]] * (2 if b % 8 in (3, 7) else 1)
        i0 = int(st * sr)
        L = int(sr * 0.6)
        if i0 >= n: break
        L = min(L, n - i0)
        tt = np.arange(L) / sr
        env = np.exp(-tt * 6)
        out[i0:i0 + L] += 0.18 * env * (np.sin(2 * math.pi * note * tt) + 0.3 * np.sin(4 * math.pi * note * tt))
    # pad
    for k, ch in enumerate(chords * 4):
        st = k * beat * 4
        i0 = int(st * sr); i1 = min(n, int((st + beat * 4) * sr))
        if i0 >= n: break
        tt = t[i0:i1] - st
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (beat * 4 - tt) / 0.4)
        out[i0:i1] += 0.05 * env * sum(np.sin(2 * math.pi * (f / 2) * tt) for f in ch)
    # soft kick on beats
    for b in range(int(dur / beat) + 1):
        i0 = int(b * beat * sr); L = min(int(sr * 0.25), n - i0)
        if L <= 0: break
        tt = np.arange(L) / sr
        out[i0:i0 + L] += 0.35 * np.exp(-tt * 18) * np.sin(2 * math.pi * (55 + 60 * np.exp(-tt * 30)) * tt)
    fade = np.minimum(1, np.minimum(t / 0.3, (dur - t) / 0.8))
    out = out * fade
    out = out / max(1e-9, np.abs(out).max()) * 0.6
    pcm = (out * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())

def render(v, preview=False):
    seq = frames_for(v)
    wd = os.path.join(ROOT, "work", v["slug"]); os.makedirs(wd, exist_ok=True)
    lines = []
    for i, (im, dur) in enumerate(seq):
        p = os.path.join(wd, f"{i:02d}.png"); im.save(p)
        lines.append(f"file '{p}'\nduration {dur}")
    lines.append(f"file '{os.path.join(wd, f'{len(seq)-1:02d}.png')}'")
    if preview:
        return [os.path.join(wd, f"{i:02d}.png") for i in range(len(seq))]
    open(os.path.join(wd, "list.txt"), "w").write("\n".join(lines) + "\n")
    total = sum(d for _, d in seq)
    wav = os.path.join(wd, "music.wav"); music(wav, total, v["id"])
    pal = PAL[v["bg"]]
    bar = "0x%02X%02X%02X" % pal["fg"]
    tmp = os.path.join(OUT, f".tmp-{v['slug']}.mp4")
    final = os.path.join(OUT, f"tidyhaus-{v['id']:02d}-{v['slug']}.mp4")
    vf = (f"fps=30,format=yuv420p,"
          f"drawbox=x=0:y=ih-14:w='iw*t/{total:.2f}':h=14:color={bar}@0.85:t=fill")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(wd, "list.txt"),
           "-i", wav, "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-r", "30", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", tmp]
    subprocess.run(cmd, check=True)
    os.replace(tmp, final)
    # cover
    seq[len(v["hook"].split()) - 1][0].convert("RGB").save(os.path.join(OUT, f"tidyhaus-{v['id']:02d}-{v['slug']}-cover.jpg"), quality=90)
    return final, total

if __name__ == "__main__":
    vids = json.load(open(os.path.join(ROOT, "videos.json")))
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "preview":
        for v in vids[:3]:
            print(render(v, preview=True))
    else:
        for v in vids:
            print(render(v))
