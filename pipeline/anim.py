"""Animated game formats (Would You Rather, quiz) rendered frame by frame with Pillow.

Each video is a list of shots. A shot has a duration, a frame function f(p) -> PIL.Image
(p goes 0..1 across the shot; static shots draw once) and an audio file that is padded or
cut to the shot length. Frames are piped straight into ffmpeg.
"""
import math, os, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
HERE = os.path.dirname(os.path.abspath(__file__))
BLACK = os.path.join(HERE, "fonts", "InterDisplay-Black.otf")
BOLD = os.path.join(HERE, "fonts", "InterDisplay-Bold.otf")
RED, BLUE = (229, 57, 53), (30, 110, 235)
GOLD, INK, CREAM = (255, 214, 64), (22, 22, 26), (250, 246, 238)


def font(p, s): return ImageFont.truetype(p, int(s))


def ease_out(p): return 1 - (1 - min(max(p, 0), 1)) ** 3


def ease_back(p):
    p = min(max(p, 0), 1); c1 = 1.70158; c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def wrap(d, text, f, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw: cur = t
        else: lines.append(cur); cur = w
    lines.append(cur)
    return lines


def text_tile(text, maxw, maxh, start=104, fill="white", stroke=6, fp=BLACK, align="center"):
    """Big wrapped text on a transparent tile, auto-shrunk to fit."""
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    size = start
    while True:
        f = font(fp, size); lines = wrap(tmp, text, f, maxw)
        if len(lines) * size * 1.12 <= maxh or size <= 44: break
        size -= 6
    lh = int(size * 1.12)
    tile = Image.new("RGBA", (maxw + 2 * stroke + 20, lh * len(lines) + 2 * stroke + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    for i, ln in enumerate(lines):
        x = tile.width / 2 if align == "center" else stroke + 10
        d.text((x, stroke + 10 + i * lh + lh / 2), ln, font=f, fill=fill, anchor="mm" if align == "center" else "lm",
               stroke_width=stroke, stroke_fill=(0, 0, 0))
    return tile


def pill(text, size, bg, fg=INK, padx=36, h=None):
    f = font(BLACK, size)
    tw = ImageDraw.Draw(Image.new("RGBA", (10, 10))).textlength(text, font=f)
    h = h or int(size * 1.8)
    t = Image.new("RGBA", (int(tw + 2 * padx), h), (0, 0, 0, 0))
    d = ImageDraw.Draw(t)
    d.rounded_rectangle([0, 0, t.width - 1, h - 1], radius=h // 2, fill=bg)
    d.text((t.width / 2, h / 2), text, font=f, fill=fg, anchor="mm")
    return t


def paste_scaled(base, tile, cx, cy, s=1.0, alpha=1.0):
    if s <= 0.01 or alpha <= 0.01: return
    t = tile
    if abs(s - 1) > 0.005:
        t = tile.resize((max(1, int(tile.width * s)), max(1, int(tile.height * s))), Image.BILINEAR)
    if alpha < 0.999:
        a = t.getchannel("A").point(lambda v: int(v * alpha)); t = t.copy(); t.putalpha(a)
    base.alpha_composite(t, (int(cx - t.width / 2), int(cy - t.height / 2)))


def ring(d, cx, cy, r, frac, col, width=18, track=(255, 255, 255, 90)):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=track, width=width)
    if frac > 0:
        d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * frac, fill=col, width=width)


# ---------------------------------------------------------------- timeline
class Timeline:
    def __init__(self, wd):
        self.wd, self.shots = wd, []

    def add(self, dur, frame, audio=None):
        """frame: PIL image (static) or callable(p) -> image."""
        self.shots.append((dur, frame, audio))

    def render(self, out_mp4, bed=None, sh=None):
        total = sum(s[0] for s in self.shots)
        vid = os.path.join(self.wd, "anim_v.mp4")
        p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                              "-crf", "20", "-pix_fmt", "yuv420p", vid], stdin=subprocess.PIPE)
        done = 0
        for dur, frame, _ in self.shots:
            n = round((done + dur) * FPS) - round(done * FPS); done += dur
            if callable(frame):
                for i in range(n):
                    p.stdin.write(frame(i / max(1, n - 1)).convert("RGB").tobytes())
            else:
                b = frame.convert("RGB").tobytes()
                for _ in range(n): p.stdin.write(b)
        p.stdin.close(); p.wait()
        # audio: pad/cut each shot's audio to its duration, then concat
        parts = []
        for k, (dur, _, au) in enumerate(self.shots):
            o = os.path.join(self.wd, f"aa{k:03d}.wav")
            if au:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", au, "-af",
                                f"aresample=44100,apad=whole_dur={dur:.4f}", "-ac", "1", "-t", f"{dur:.4f}", o], check=True)
            else:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                                "-t", f"{dur:.4f}", o], check=True)
            parts.append(o)
        lst = os.path.join(self.wd, "aa.txt"); open(lst, "w").write("".join(f"file '{x}'\n" for x in parts))
        aud = os.path.join(self.wd, "anim_a.wav")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, aud], check=True)
        tmp = out_mp4 + ".tmp.mp4"
        inputs = ["-i", vid, "-i", aud] + (["-i", bed] if bed else [])
        mix = ("[2:a]volume=0.09[m];[1:a][m]amix=inputs=2:duration=first:normalize=0,"
               "loudnorm=I=-14:TP=-1.5:LRA=11[a]") if bed else "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", mix, "-map", "0:v",
                        "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", tmp], check=True)
        os.replace(tmp, out_mp4)
        return total


# ---------------------------------------------------------------- sound effects
def sfx(wd, name, kind):
    out = os.path.join(wd, f"sfx_{name}.wav")
    if os.path.exists(out): return out
    graphs = {
        "whoosh": "anoisesrc=d=0.35:c=pink:a=0.5,highpass=f=900,lowpass=f=5000,afade=t=in:d=0.12,afade=t=out:st=0.15:d=0.2",
        "tick": "sine=f=1046:d=0.07,afade=t=out:st=0.03:d=0.04",
        "tock": "sine=f=1568:d=0.12,afade=t=out:st=0.05:d=0.07",
        "pop": "sine=f=660:d=0.12,asetrate=44100*1.5,aresample=44100,afade=t=out:st=0.04:d=0.08",
        "ding": "sine=f=1318:d=0.5,afade=t=out:st=0.05:d=0.45",
        "buzz": "sine=f=150:d=0.25,afade=t=out:st=0.1:d=0.15",
    }
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", graphs[kind], "-ar", "44100", "-ac", "1",
                    out], check=True)
    return out


def layer(wd, name, *clips):
    """Mix short clips that all start at 0 (e.g. voice + whoosh)."""
    out = os.path.join(wd, f"mix_{name}.wav")
    ins = []
    for c in clips: ins += ["-i", c]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *ins, "-filter_complex",
                    "".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono[a{i}];" for i in range(len(clips))) +
                    "".join(f"[a{i}]" for i in range(len(clips))) +
                    f"amix=inputs={len(clips)}:duration=longest:normalize=0[o]", "-map", "[o]", out], check=True)
    return out


def seq(wd, name, *pairs):
    """Concatenate (clip, start_time) into one track."""
    out = os.path.join(wd, f"seq_{name}.wav")
    ins, fl = [], ""
    for i, (c, t) in enumerate(pairs):
        ins += ["-i", c]; fl += f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,adelay={int(t*1000)}[d{i}];"
    fl += "".join(f"[d{i}]" for i in range(len(pairs))) + f"amix=inputs={len(pairs)}:duration=longest:normalize=0[o]"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *ins, "-filter_complex", fl, "-map", "[o]", out], check=True)
    return out


# ---------------------------------------------------------------- Would You Rather
def wyr_video(plan, wd, voice, duration, out_mp4, bed):
    tl = Timeline(wd)
    title = pill(plan.get("title_card", "WOULD YOU RATHER?"), 54, (255, 255, 255))
    total_q = len(plan["questions"])

    def base(red_tile, blue_tile, rx=0, bx=0, rs=1.0, bs=1.0, flash=0.0, counter=None):
        im = Image.new("RGBA", (W, H), RED + (255,))
        d = ImageDraw.Draw(im)
        d.rectangle([0, H // 2, W, H], fill=BLUE)
        if flash > 0:
            ov = Image.new("RGBA", (W, H), (255, 255, 255, int(110 * flash))); im.alpha_composite(ov)
        if red_tile: paste_scaled(im, red_tile, W / 2 + rx, H * 0.27, rs)
        if blue_tile: paste_scaled(im, blue_tile, W / 2 + bx, H * 0.75, bs)
        paste_scaled(im, title, W / 2, 205)
        if counter: paste_scaled(im, counter, W / 2, 300)
        return im

    def center_badge(im, txt, s=1.0, ring_frac=None, col=INK):
        d = ImageDraw.Draw(im); r = int(125 * s)
        if r > 2:
            d.ellipse([W/2 - r, H/2 - r, W/2 + r, H/2 + r], fill=(255, 255, 255), outline=INK, width=max(1, int(8 * s)))
            if ring_frac is not None:
                d.arc([W/2 - r - 22, H/2 - r - 22, W/2 + r + 22, H/2 + r + 22], -90, -90 + 360 * ring_frac,
                      fill=GOLD, width=20)
            d.text((W / 2, H / 2), txt, font=font(BLACK, (110 if len(txt) < 3 else 66) * s), fill=col, anchor="mm")
        return im

    # intro: hook text slams in
    a = os.path.join(wd, "wi.mp3"); voice(plan["intro"], a); di = duration(a)
    hook_r = text_tile(plan["intro_red"], W - 180, 520, 120)
    hook_b = text_tile(plan["intro_blue"], W - 180, 520, 120)
    def intro(p, hr=hook_r, hb=hook_b):
        t = p * di
        s1 = ease_back(t / 0.35); s2 = ease_back((t - 0.25) / 0.35)
        im = base(hr, hb, rs=max(0.01, s1), bs=max(0.01, s2))
        return center_badge(im, "VS", ease_back((t - 0.4) / 0.3))
    tl.add(di + 0.1, intro, layer(wd, "intro", a, sfx(wd, "whoosh", "whoosh")))

    for i, q in enumerate(plan["questions"]):
        counter = pill(f"{i+1} / {total_q}", 40, (0, 0, 0, 120), (255, 255, 255))
        rt = text_tile(q["red"], W - 180, 560, 104); bt = text_tile(q["blue"], W - 180, 560, 104)
        line = f"Would you rather {q['red']}... or {q['blue']}?"
        a = os.path.join(wd, f"wq{i}.mp3"); voice(line, a); dq = duration(a)
        def ask(p, rt=rt, bt=bt, dq=dq, counter=counter):
            t = p * (dq + 0.15)
            rx = -W * (1 - ease_out(t / 0.4)); bx = W * (1 - ease_out((t - 0.12) / 0.4))
            im = base(rt, bt, rx, bx, counter=counter)
            return center_badge(im, "OR", ease_back((t - 0.35) / 0.3))
        tl.add(dq + 0.15, ask, layer(wd, f"ask{i}", a, sfx(wd, "whoosh", "whoosh")))
        static = center_badge(base(rt, bt, counter=counter), "OR")
        for n in (3, 2, 1):
            def cd(p, rt=rt, bt=bt, n=n, counter=counter):
                pulse = 1 + 0.03 * math.sin(p * math.pi)
                im = base(rt, bt, rs=pulse, bs=pulse, counter=counter)
                return center_badge(im, str(n), ease_back(p / 0.25) if p < 0.25 else 1.0, ring_frac=1 - p)
            tl.add(0.8, cd, sfx(wd, "tick" if n > 1 else "tock", "tick" if n > 1 else "tock"))
        def done(p, rt=rt, bt=bt, counter=counter):
            im = base(rt, bt, flash=max(0, 1 - p * 3), counter=counter)
            im = center_badge(im, "?", ease_back(p / 0.4))
            tag = pill("RED OR BLUE? COMMENT", 44, GOLD)
            paste_scaled(im, tag, W / 2, H / 2 + 220, ease_back((p - 0.2) / 0.4))
            return im
        tl.add(0.7, done, sfx(wd, "pop", "pop"))

    a = os.path.join(wd, "wo.mp3"); voice(plan["outro"], a); do = duration(a)
    ot = text_tile("COMMENT YOUR PICKS BELOW", W - 160, 600, 120)
    def outro(p):
        im = Image.new("RGBA", (W, H), INK + (255,))
        paste_scaled(im, title, W / 2, 205)
        paste_scaled(im, ot, W / 2, H / 2, ease_back(p * do / 0.4))
        d = ImageDraw.Draw(im)
        for k in range(3):
            y = H / 2 + 360 + k * 60 - 30 * math.sin((p * do * 3 + k * 0.3) * math.pi)
            d.polygon([(W/2 - 40, y), (W/2 + 40, y), (W/2, y + 40)], fill=GOLD)
        return im
    tl.add(do + 0.5, outro, a)
    return tl.render(out_mp4, bed)


# ---------------------------------------------------------------- Quiz
def quiz_video(plan, wd, voice, duration, out_mp4, bed):
    tl = Timeline(wd)
    title = pill(plan.get("title_card", "CLEANING QUIZ"), 52, GOLD)
    BG = (24, 27, 36)
    nq = len(plan["questions"])

    def opt_tile(letter, text, state):
        w, h = W - 180, 150
        t = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(t)
        bg = {"normal": (255, 255, 255), "right": (52, 199, 89), "wrong": (60, 64, 76)}[state]
        fg = INK if state == "normal" else (255, 255, 255)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=40, fill=bg)
        d.ellipse([22, 25, 122, 125], fill=(BG if state == "normal" else (255, 255, 255, 60)))
        d.text((72, 75), letter, font=font(BLACK, 56), fill=(255, 255, 255), anchor="mm")
        f = font(BOLD, 52)
        while d.textlength(text, font=f) > w - 200 and f.size > 34: f = font(BOLD, f.size - 4)
        d.text((150, 75), text, font=f, fill=fg, anchor="lm")
        if state == "right": d.text((w - 60, 75), "✓", font=font(BOLD, 64), fill=(255, 255, 255), anchor="mm")
        return t

    def base(qtile=None, qy=520, counter=None):
        im = Image.new("RGBA", (W, H), BG + (255,))
        d = ImageDraw.Draw(im)
        for k in range(0, H, 120):  # subtle stripes
            d.rectangle([0, k, W, k + 60], fill=(27, 30, 40))
        paste_scaled(im, title, W / 2, 200)
        if counter: paste_scaled(im, counter, W / 2, 300)
        if qtile: paste_scaled(im, qtile, W / 2, qy)
        return im

    # intro
    a = os.path.join(wd, "qi.mp3"); voice(plan["intro"], a); di = duration(a)
    it = text_tile(plan["intro_card"], W - 160, 700, 120, fill=GOLD)
    tl.add(di + 0.1, lambda p: (lambda im: (paste_scaled(im, it, W/2, H/2, ease_back(p * di / 0.4)), im)[1])(base()),
           layer(wd, "qintro", a, sfx(wd, "whoosh", "whoosh")))

    for i, q in enumerate(plan["questions"]):
        counter = pill(f"QUESTION {i+1} / {nq}", 38, (255, 255, 255, 40), (230, 232, 240))
        qt = text_tile(q["q"], W - 160, 380, 88)
        opts = [opt_tile("ABC"[k], o, "normal") for k, o in enumerate(q["options"])]
        oy = [900 + k * 185 for k in range(len(opts))]
        line = q["q"] + " " + ". ".join(f"{'ABC'[k]}, {o}" for k, o in enumerate(q["options"])) + "."
        a = os.path.join(wd, f"qq{i}.mp3"); voice(line, a); dq = duration(a)
        def ask(p, qt=qt, opts=opts, oy=oy, dq=dq, counter=counter):
            t = p * (dq + 0.1)
            im = base(qt, 520 - 80 * (1 - ease_out(t / 0.35)), counter)
            for k, (o, y) in enumerate(zip(opts, oy)):
                x = W / 2 + W * (1 - ease_out((t - 0.25 - 0.12 * k) / 0.35))
                paste_scaled(im, o, x, y)
            return im
        tl.add(dq + 0.1, ask, layer(wd, f"qask{i}", a, sfx(wd, "whoosh", "whoosh")))
        cy = oy[-1] + 260
        for n in (3, 2, 1):
            def cd(p, qt=qt, opts=opts, oy=oy, n=n, counter=counter):
                im = base(qt, 520, counter)
                for o, y in zip(opts, oy): paste_scaled(im, o, W / 2, y)
                d = ImageDraw.Draw(im)
                ring(d, W / 2, cy, 95, 1 - p, GOLD, 18)
                s = ease_back(p / 0.25) if p < 0.25 else 1.0
                d.text((W / 2, cy), str(n), font=font(BLACK, 110 * max(0.05, s)), fill=(255, 255, 255), anchor="mm")
                return im
            tl.add(0.8, cd, sfx(wd, "tick" if n > 1 else "tock", "tick" if n > 1 else "tock"))
        right = [opt_tile("ABC"[k], o, "right" if k == q["answer"] else "wrong") for k, o in enumerate(q["options"])]
        why = text_tile(q.get("why", ""), W - 200, 230, 50, fill=(225, 228, 236), stroke=0, fp=BOLD) if q.get("why") else None
        rv = f"It's {'ABC'[q['answer']]}. {q.get('why','')}"
        a = os.path.join(wd, f"qr{i}.mp3"); voice(rv, a); dr = duration(a)
        def reveal(p, qt=qt, opts=opts, right=right, oy=oy, why=why, dr=dr, ans=q["answer"], counter=counter):
            t = p * (dr + 0.4)
            im = base(qt, 520, counter)
            for k, (o, r, y) in enumerate(zip(opts, right, oy)):
                if t < 0.12: paste_scaled(im, o, W / 2, y)
                else:
                    s = 1 + (0.07 * math.sin(min(1, (t - 0.12) / 0.35) * math.pi) if k == ans else 0)
                    paste_scaled(im, r, W / 2 + (math.sin(t * 60) * 10 * max(0, 1 - t * 3) if k != ans else 0), y, s)
            if why: paste_scaled(im, why, W / 2, oy[-1] + 250, 1, min(1, max(0, (t - 0.3) / 0.3)))
            return im
        tl.add(dr + 0.4, reveal, seq(wd, f"rev{i}", (sfx(wd, "ding", "ding"), 0), (a, 0.25)))

    a = os.path.join(wd, "qo.mp3"); voice(plan["outro"], a); do = duration(a)
    ot = text_tile(plan["outro_card"], W - 160, 700, 120, fill=GOLD)
    tl.add(do + 0.5, lambda p: (lambda im: (paste_scaled(im, ot, W/2, H/2, ease_back(p * do / 0.4)), im)[1])(base()), a)
    return tl.render(out_mp4, bed)
