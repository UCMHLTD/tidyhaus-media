#!/usr/bin/env python3
"""Mirror edit of a supplied speech clip (one picture per key word) - rendered locally.

  python3 tools/mirror_speech.py plan.json clip.mp4 words.json out.mp4

plan: {"segments": [[start, end], ...]   cut list from the source clip, in order
       "crop": [w, h, x, y]                 picture area of the source for the inset
       "label": "SPEAKER NAME"              shown under the inset
       "photo_dir": "assets/photos/<set>"   photos named <key>.jpg
       "scenes": [{"at": trigger, "layout", "small", "big", "photo": key}, ...]
       "end_text": optional end card}
words.json: [[word, start, end], ...] timings in the SOURCE clip (e.g. from a Whisper pass).
Uses pipeline/mirror.py for the scene look. Nothing is uploaded anywhere.
"""
import json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import mirror as M

W, H, FPS = M.W, M.H, M.FPS
IW, IH, ITOP = 480, 270, 110          # inset size / top
STACK_TOP, CIRCLE = 470, 600


class SpeechScene(M.Scene):
    def __init__(self, sc, photo):
        super().__init__(sc, None)
        L = self.layout
        if photo and L in ("circle", "red"):
            self.photo = M.circle_photo(photo, CIRCLE)
            self.ring = Image.new("RGBA", (CIRCLE + 80,) * 2, (0, 0, 0, 0))
            ImageDraw.Draw(self.ring).ellipse([0, 0, CIRCLE + 79, CIRCLE + 79], fill=M.RED if L == "circle" else M.WHITE)
        if photo and L == "dark":
            from PIL import ImageOps, ImageEnhance, ImageFilter
            img = ImageOps.fit(M.grey(Image.open(photo), 1.2), (W, H), Image.LANCZOS)
            self.full = ImageEnhance.Brightness(img.filter(ImageFilter.GaussianBlur(6))).enhance(0.3).convert("RGBA")
        self.big_t = M.type_tile(self.big, M.BLACK, 940, 200 if L in ("type", "dark") else 130,
                                 M.INK if L in ("circle", "type") else M.WHITE,
                                 M.RED if L in ("circle", "type", "dark") else M.INK)

    def _layout(self):
        gap = 30
        hs = self.small_t.height if self.small_t else 0
        hb = self.big_t.height
        hc = CIRCLE + 80 if self.photo is not None else 0
        total = hs + (gap if hs else 0) + hb + (gap if hc else 0) + hc
        top = STACK_TOP + max(0, (1640 - STACK_TOP - total) / 2)
        self.ys = top + hs / 2
        self.yb = top + hs + (gap if hs else 0) + hb / 2
        self.yc = top + hs + (gap if hs else 0) + hb + gap + hc / 2


def main(plan_p, clip, words_p, out):
    plan = json.load(open(plan_p)); words = json.load(open(words_p))
    wd = os.path.splitext(out)[0] + "_work"; os.makedirs(wd, exist_ok=True)
    segs = plan["segments"]
    # 1) cut audio (short fades at the joins) and remap word timings
    parts, filt = [], []
    for i, (a, b) in enumerate(segs):
        filt.append(f"[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,afade=t=out:st={b - a - 0.05:.3f}:d=0.05[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=0:a=1[c];[c]loudnorm=I=-16:TP=-1.5:LRA=11[out]")
    speech = os.path.join(wd, "speech.wav")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", clip, "-filter_complex", ";".join(filt),
                    "-map", "[out]", "-ar", "44100", "-ac", "1", speech], check=True)
    cut_words, off = [], 0.0
    for a, b in segs:
        for w, s, e in words:
            if s >= a - 0.05 and e <= b + 0.1: cut_words.append((w, off + max(0, s - a), off + min(b, e) - a))
        off += b - a
    total_speech = off
    # 2) cut inset video, piped as raw frames
    cw, ch, cx, cy = plan["crop"]
    vf = []
    for i, (a, b) in enumerate(segs):
        vf.append(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS,fps={FPS},crop={cw}:{ch}:{cx}:{cy},scale={IW}:{IH}[v{i}]")
    vf.append("".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[vo]")
    src = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", clip, "-filter_complex", ";".join(vf),
                            "-map", "[vo]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    mask = Image.new("L", (IW, IH), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, IW - 1, IH - 1], radius=28, fill=255)
    label = M.type_tile(plan.get("label", ""), M.BOLD, 700, 40, M.WHITE) if plan.get("label") else None

    # 3) scenes on trigger words
    starts, wi = [], 0
    for sc in plan["scenes"]:
        trig = M.norm(sc["at"]); found = None
        for j in range(wi, len(cut_words)):
            if M.norm(cut_words[j][0]) == trig: found = j; break
        if found is None: raise SystemExit(f"trigger not found in order: {sc['at']!r} (after word {wi})")
        starts.append(max(0.0, cut_words[found][1] - 0.08)); wi = found + 1
    starts[0] = 0.0
    scenes = []
    for sc in plan["scenes"]:
        ph = os.path.join(ROOT, plan["photo_dir"], sc["photo"] + ".jpg") if sc.get("photo") else None
        if ph and not os.path.exists(ph): print("missing photo", ph); ph = None
        scenes.append(SpeechScene(sc, ph))
    tail = 1.8 if plan.get("end_text") else 0.4
    total = total_speech + tail
    ends = starts[1:] + [total_speech + 0.2]
    endim = M.end_tile(plan["end_text"]) if plan.get("end_text") else None
    bed = os.path.join(wd, "pad.wav"); M.pad_bed(bed, total + 1)
    enc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", speech, "-i", bed, "-filter_complex",
                            "[1:a]apad[v];[2:a]volume=0.12[b];[v][b]amix=inputs=2:duration=longest:normalize=0[a]",
                            "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out],
                           stdin=subprocess.PIPE)
    k, last = 0, None
    for i in range(int(total * FPS)):
        t = i / FPS
        raw = src.stdout.read(IW * IH * 3)
        if len(raw) == IW * IH * 3: last = Image.frombytes("RGB", (IW, IH), raw)
        if endim is not None and t >= ends[-1]:
            fr = endim.copy()
        else:
            while k + 1 < len(starts) and t >= starts[k + 1]: k += 1
            fr = scenes[k].frame(t - starts[k], ends[k] - starts[k])
            if last is not None:
                shadow = Image.new("RGBA", (IW + 16, IH + 16), (0, 0, 0, 0))
                ImageDraw.Draw(shadow).rounded_rectangle([0, 0, IW + 15, IH + 15], radius=34,
                                                         fill=M.WHITE + (255,) if scenes[k].layout != "red" else M.INK + (255,))
                fr.alpha_composite(shadow, ((W - IW - 16) // 2, ITOP - 8))
                fr.paste(last, ((W - IW) // 2, ITOP), mask)
                if label is not None:
                    pill = Image.new("RGBA", (label.width, label.height + 6), M.INK + (235,))
                    pill.alpha_composite(label, (0, 6))
                    fr.alpha_composite(pill, ((W - pill.width) // 2, ITOP + IH + 18))
            if 0 < t - starts[k] < 0.05 and k > 0:
                fr = Image.blend(fr.convert("RGB"), Image.new("RGB", (W, H), M.WHITE), 0.3).convert("RGBA")
        enc.stdin.write(fr.convert("RGB").tobytes())
    enc.stdin.close(); enc.wait(); src.kill()
    print("wrote", out, round(total, 2), "s")


if __name__ == "__main__":
    main(*sys.argv[1:5])
