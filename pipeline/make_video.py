import time
#!/usr/bin/env python3
"""TidyHaus video pipeline.

For every plan in plans/*.json without a result in results/, it:
  1. voices the script with ElevenLabs (word timings included),
  2. finds real cleaning footage on Pexels for each beat,
  3. has GPT-6.3 Astra pick the best clip for each beat from contact sheets,
  4. renders a 1080x1920 TikTok video: footage cut to the voice, bold word captions,
     quiet music bed,
  5. has Astra score the finished cut (frame strip + transcript); under PASS_SCORE it
     re-cuts once with fresh clips,
  6. writes videos/<id>-<slug>.mp4, -strip.jpg, -cover.jpg and results/<slug>.json.

Env: PEXELS_API_KEY, ELEVENLABS_API_KEY, OPENAI_API_KEY (Astra optional: falls back to
first-candidate picks and no score). OFFLINE=1 uses fake voice + test footage.
"""
import base64, glob, json, math, os, re, shutil, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANS, RESULTS, VIDEOS = (os.path.join(ROOT, d) for d in ("plans", "results", "videos"))
WORK = os.path.join(ROOT, "pipeline", "work")
FONT_BLACK = os.path.join(ROOT, "pipeline", "fonts", "InterDisplay-Black.otf")
FONT_BOLD = os.path.join(ROOT, "pipeline", "fonts", "InterDisplay-Bold.otf")
W, H, FPS = 1080, 1920, 30
OFFLINE = os.environ.get("OFFLINE") == "1"
ASTRA = os.environ.get("ASTRA_MODEL", "gpt-6.3-astra")
VOICE = os.environ.get("ELEVEN_VOICE_ID", "onwK4e9ZLuTAKqWW03F9")  # "Daniel": male, British, calm/serious
PASS_SCORE = float(os.environ.get("PASS_SCORE", "7"))
SESSION = None


def http():
    global SESSION
    if SESSION is None:
        import requests
        SESSION = requests.Session()
    return SESSION


def sh(cmd):
    subprocess.run(cmd, check=True)


def log(*a):
    print("[pipeline]", *a, flush=True)


# ---------------------------------------------------------------- voice
def voice(text, out_mp3):
    """Returns list of (word, start, end)."""
    if OFFLINE:
        words = text.split()
        dur = 0.36 * len(words) + 0.6
        sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            f"sine=frequency=180:duration={dur}", "-af", "volume=0.05", out_mp3])
        t, res = 0.3, []
        for w in words:
            res.append((w, t, t + 0.3)); t += 0.36
        return res
    global ELEVEN_DOWN
    if ELEVEN_DOWN or os.environ.get("TTS_FALLBACK") == "1":
        return free_voice(text, out_mp3)
    r = http().post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}/with-timestamps",
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
        json={"text": text, "model_id": os.environ.get("ELEVEN_MODEL", "eleven_multilingual_v2"),
              "voice_settings": {"stability": 0.6, "similarity_boost": 0.75, "style": 0.12,
                                 "use_speaker_boost": True, "speed": float(os.environ.get("VOICE_SPEED", "1.0"))}},
        timeout=120)
    if r.status_code in (401, 402, 429) and os.environ.get("TTS_AUTO_FALLBACK", "1") == "1":
        log("ElevenLabs", r.status_code, "-> free fallback voice for the rest of this run")
        ELEVEN_DOWN = True
        return free_voice(text, out_mp3)
    r.raise_for_status()
    j = r.json()
    open(out_mp3, "wb").write(base64.b64decode(j["audio_base64"]))
    al = j.get("alignment") or j.get("normalized_alignment")
    chars, st, en = al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]
    res, cur, cs = [], "", None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur: res.append((cur, cs, pe)); cur = ""
            continue
        if not cur: cs = s
        cur += c; pe = e
    if cur: res.append((cur, cs, pe))
    return res


ELEVEN_DOWN = False
# Temporary free fallback (owner approved 2026-12-21 while ElevenLabs is out of characters):
# Daniel -> British male, Brian -> American male. Remove once ElevenLabs is back.
FREE_VOICES = {"onwK4e9ZLuTAKqWW03F9": "en-GB-RyanNeural", "nPczCjzI2devNBz1zQrb": "en-US-AndrewNeural"}


def free_voice(text, out_mp3):
    import asyncio, edge_tts
    v = FREE_VOICES.get(VOICE, "en-GB-RyanNeural")
    pct = round((float(os.environ.get("VOICE_SPEED", "1.0")) - 1) * 100)
    res = []

    async def run():
        comm = edge_tts.Communicate(text, v, rate=f"{pct:+d}%", boundary="WordBoundary")
        with open(out_mp3, "wb") as f:
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    s0 = ch["offset"] / 1e7
                    res.append([ch["text"], s0, s0 + ch["duration"] / 1e7])
    for attempt in range(4):  # edge-tts sometimes drops the connection; retry with a pause
        try:
            res.clear(); asyncio.run(run()); break
        except Exception as e:
            if attempt == 3: raise
            log("edge-tts retry", attempt + 1, type(e).__name__, repr(text[:80])); time.sleep(5 * (attempt + 1))
    # edge-tts boundaries drop punctuation; re-attach it from the original text so captions match
    toks = text.split(); out, ti = [], 0
    for w, s0, e0 in res:
        word = w
        while ti < len(toks):
            core = re.sub(r"[^\w']", "", toks[ti]).lower()
            if core and core == re.sub(r"[^\w']", "", w).lower():
                word = toks[ti]; ti += 1; break
            if not core: ti += 1; continue
            break
        out.append((word, s0, e0))
    return out


def media_duration(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


# ---------------------------------------------------------------- footage
def pexels_candidates(queries, exclude, n=6):
    if OFFLINE:
        return [{"id": f"test{abs(hash(q)) % 10000}{i}", "duration": 12, "q": q, "link": None,
                 "credit": "test", "url": ""} for i, q in enumerate((queries * 4)[:n])]
    if os.environ.get("PIXABAY_API_KEY"):
        return pixabay_candidates(queries, exclude, n)
    out, seen = [], set(exclude)
    for q in queries:
        for orient in ("portrait", None):
            params = {"query": q, "per_page": 15, "size": "medium"}
            if orient: params["orientation"] = orient
            r = http().get("https://api.pexels.com/videos/search", params=params,
                           headers={"Authorization": os.environ["PEXELS_API_KEY"]}, timeout=60)
            r.raise_for_status()
            for v in r.json().get("videos", []):
                if v["id"] in seen or v.get("duration", 0) < 4: continue
                files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and f.get("width")]
                if not files: continue
                # smallest file that is still at least 720 on its short side
                files.sort(key=lambda f: f["width"] * f["height"])
                good = [f for f in files if min(f["width"], f["height"]) >= 720] or files[-1:]
                f = good[0]
                seen.add(v["id"])
                out.append({"id": v["id"], "duration": v["duration"], "q": q, "link": f["link"],
                            "portrait": f["height"] > f["width"], "credit": v.get("user", {}).get("name", ""),
                            "url": v.get("url", "")})
                if len(out) >= n: return out
            if len(out) >= n: return out
    return out


def pixabay_candidates(queries, exclude, n=6):
    out, seen = [], set(exclude)
    for q in queries:
        r = http().get("https://pixabay.com/api/videos/", timeout=60,
                       params={"key": os.environ["PIXABAY_API_KEY"], "q": q[:100], "per_page": 30,
                               "safesearch": "true", "order": "popular"})
        r.raise_for_status()
        hits = r.json().get("hits", [])
        seen_n = {str(x).removeprefix("pb") for x in seen}
        # vertical clips first, then the rest
        hits.sort(key=lambda h: 0 if h["videos"]["medium"].get("height", 0) > h["videos"]["medium"].get("width", 1) else 1)
        for h in hits:
            if str(h["id"]) in seen_n or h.get("duration", 0) < 4: continue
            v = h["videos"]
            f = next((v[k] for k in ("medium", "large", "small") if v.get(k, {}).get("url")
                      and min(v[k]["width"], v[k]["height"]) >= 640), None)
            if not f: continue
            seen_n.add(str(h["id"]))
            out.append({"id": f"pb{h['id']}", "duration": h["duration"], "q": q, "link": f["url"],
                        "portrait": f["height"] > f["width"], "credit": h.get("user", ""),
                        "url": h.get("pageURL", "")})
            if len(out) >= n: return out
    return out


def fetch_clip(c, dest):
    if os.path.exists(dest): return dest
    if OFFLINE:
        hue = (abs(hash(str(c["id"]))) % 360)
        sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
            f"testsrc2=size=720x1280:rate=30:duration=12,hue=h={hue}", "-c:v", "libx264", "-preset", "ultrafast",
            dest])
        return dest
    with http().get(c["link"], stream=True, timeout=180) as r:
        r.raise_for_status()
        with open(dest + ".part", "wb") as f:
            for chunk in r.iter_content(1 << 20): f.write(chunk)
    os.replace(dest + ".part", dest)
    return dest


def frame_at(src, t, w=240):
    p = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1",
                        "-vf", f"scale={w}:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                       capture_output=True)
    from io import BytesIO
    return Image.open(BytesIO(p.stdout)).convert("RGB")


def contact_sheet(beat_idx, cands, paths, out):
    """One row per candidate: 4 frames across its length, labelled."""
    rows = []
    for k, (c, p) in enumerate(zip(cands, paths)):
        d = max(1.0, media_duration(p))
        frames = [frame_at(p, d * f) for f in (0.1, 0.35, 0.6, 0.85)]
        fh = max(f.height for f in frames)
        row = Image.new("RGB", (240 * 4 + 90, fh), (20, 20, 20))
        ImageDraw.Draw(row).text((20, fh // 2 - 30), f"#{k}", font=ImageFont.truetype(FONT_BLACK, 48), fill="white")
        for i, f in enumerate(frames): row.paste(f, (90 + 240 * i, 0))
        rows.append(row)
    sheet = Image.new("RGB", (rows[0].width, sum(r.height for r in rows) + 8 * len(rows)), (0, 0, 0))
    y = 0
    for r in rows: sheet.paste(r, (0, y)); y += r.height + 8
    sheet.thumbnail((1100, 1800))
    sheet.save(out, quality=80)
    return out


# ---------------------------------------------------------------- Astra
def astra(system, parts, schema, name):
    if OFFLINE or not os.environ.get("OPENAI_API_KEY"):
        return None
    content = []
    for p in parts:
        if isinstance(p, str): content.append({"type": "input_text", "text": p})
        else:
            b64 = base64.b64encode(open(p["image"], "rb").read()).decode()
            content.append({"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"})
    body = {"model": ASTRA,
            "input": [{"role": "system", "content": [{"type": "input_text", "text": system}]},
                      {"role": "user", "content": content}],
            "text": {"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}}}
    r = http().post("https://api.openai.com/v1/responses", json=body, timeout=300,
                    headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    if r.status_code >= 400:
        log("Astra error", r.status_code, r.text[:500]); return None
    j = r.json()
    for item in j.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    return json.loads(c["text"])
    return None


DIRECT_SYS = ("You are the editor for TidyHaus, a faceless UK cleaning/organising TikTok account. For each beat of "
              "the voiceover you get a contact sheet of candidate stock clips (#0, #1, ...; each row is 4 frames "
              "across the clip). Pick the clip that best SHOWS what that line says, favouring oddly satisfying, "
              "close-up, high-contrast cleaning action (dirt being removed, before→after, smooth wipes, "
              "organising snaps into place). Avoid people's faces, logos, text overlays, dark or blurry clips, "
              "and repeating the same look twice in a row. start_fraction is where in the clip (0-0.8) to start "
              "so the best action is on screen.")
DIRECT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["picks"],
                 "properties": {"picks": {"type": "array", "items": {
                     "type": "object", "additionalProperties": False,
                     "required": ["beat", "clip", "start_fraction", "why"],
                     "properties": {"beat": {"type": "integer"}, "clip": {"type": "integer"},
                                    "start_fraction": {"type": "number"}, "why": {"type": "string"}}}}}}
REVIEW_SYS = ("You are the quality gate for TidyHaus, a faceless UK cleaning/organising TikTok account building "
              "followers before earning TikTok Shop affiliate commission. Score the finished short 1-10 from its "
              "frame strip (left to right = start to end) and voiceover transcript. Weighting: hook in the first "
              "2 seconds 30%; satisfying, real, clearly shown cleaning/organising visuals that match the words "
              "25%; pacing and caption readability 20%; originality / not spammy 15%; caption + hashtags 10%. "
              "Fail misleading claims. 7+ = post. Always return an improved TikTok caption (max 150 chars, "
              "British English, soft CTA such as 'follow for daily resets', 3-5 hashtags incl. #ukhome).")
REVIEW_SCHEMA = {"type": "object", "additionalProperties": False,
                 "required": ["score", "hook", "visuals", "feedback", "improved_caption"],
                 "properties": {"score": {"type": "number"}, "hook": {"type": "string"},
                                "visuals": {"type": "string"}, "feedback": {"type": "string"},
                                "improved_caption": {"type": "string"}}}


# ---------------------------------------------------------------- captions
def ass_time(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass(words, out, accent="&H0066D9F5"):
    """2-3 word chunks, current word highlighted, pop-in."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter Display Black,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,5,80,80,0

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines, chunk = [], []
    for w in words:
        chunk.append(w)
        if len(chunk) == 3 or re.search(r"[.,!?…:]$", w[0]) or (len(chunk) == 2 and len(w[0]) > 8):
            lines.append(chunk); chunk = []
    if chunk: lines.append(chunk)
    ev = []
    for li, ch in enumerate(lines):
        nxt = lines[li + 1][0][1] if li + 1 < len(lines) else ch[-1][2] + 0.4
        for wi, w in enumerate(ch):
            st = w[1]
            en = ch[wi + 1][1] if wi + 1 < len(ch) else nxt
            parts = []
            for k, x in enumerate(ch):
                txt = re.sub(r"[{}\\]", "", x[0]).upper()
                parts.append(("{\\c" + accent + "}" + txt + "{\\c&H00FFFFFF&}") if k == wi else txt)
            pop = "{\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}" if wi == 0 else ""
            ev.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{{\\pos({W//2},1180)}}{pop}{' '.join(parts)}")
    open(out, "w").write(head + "\n".join(ev) + "\n")


def music_bed(path, dur):
    sr = 44100; n = int(sr * dur); t = np.arange(n) / sr
    chords = [[261.63, 329.63, 392.0], [220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66]]
    beat = 60 / 100; out = np.zeros(n)
    for b in range(int(dur / (beat / 2)) + 1):
        st = b * beat / 2; i0 = int(st * sr)
        if i0 >= n: break
        ch = chords[int(st / (beat * 4)) % 4]; note = ch[[0, 2, 1, 2][b % 4]] * 2
        L = min(int(sr * 0.5), n - i0); tt = np.arange(L) / sr
        out[i0:i0 + L] += 0.12 * np.exp(-tt * 7) * np.sin(2 * math.pi * note * tt)
    for b in range(int(dur / beat) + 1):
        i0 = int(b * beat * sr); L = min(int(sr * 0.2), n - i0)
        if L <= 0: break
        tt = np.arange(L) / sr
        out[i0:i0 + L] += 0.3 * np.exp(-tt * 20) * np.sin(2 * math.pi * (50 + 50 * np.exp(-tt * 30)) * tt)
    out *= np.minimum(1, np.minimum(t / 0.2, (dur - t) / 0.6))
    out = out / max(1e-9, np.abs(out).max()) * 0.5
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((out * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- render
def beat_spans(plan, words, total):
    """Map each beat's text onto the spoken words -> (start, end)."""
    spans, i = [], 0
    for bi, b in enumerate(plan["beats"]):
        n = len(b["text"].split())
        seg = words[i:i + n] or words[-1:]
        st = 0.0 if bi == 0 else seg[0][1]
        spans.append([st, None]); i += n
    for k in range(len(spans)):
        spans[k][1] = spans[k + 1][0] if k + 1 < len(spans) else total
    return spans


def render(plan, words, vo_mp3, picks, wd, out_mp4):
    total = media_duration(vo_mp3) + 0.5
    spans = beat_spans(plan, words, total)
    segs = []
    for k, ((st, en), (clip_path, start_frac)) in enumerate(zip(spans, picks)):
        dur = max(0.6, en - st)
        cd = media_duration(clip_path)
        ss = min(max(0.0, start_frac) * cd, max(0.0, cd - dur - 0.1))
        rate = 1.0
        if cd < dur + 0.1:  # stretch short clips a touch rather than freeze
            rate = max(0.6, cd / (dur + 0.1)); ss = 0
        seg = os.path.join(wd, f"seg{k:02d}.mp4")
        zoom = "1.0+0.04*t/%.2f" % dur
        vf = (f"setpts={1/rate:.4f}*PTS,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"scale=iw*({zoom}):ih*({zoom}):eval=frame,crop={W}:{H},fps={FPS},"
              f"eq=contrast=1.06:saturation=1.12,format=yuv420p")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ss:.2f}", "-i", clip_path, "-t", f"{dur:.3f}",
            "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", str(FPS), seg])
        segs.append(seg)
    lst = os.path.join(wd, "segs.txt")
    open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    joined = os.path.join(wd, "joined.mp4")
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    ass = os.path.join(wd, "caps.ass"); write_ass(words, ass)
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, total)
    fontsdir = os.path.dirname(FONT_BLACK)
    tmp = out_mp4 + ".tmp.mp4"
    sh(["ffmpeg", "-loglevel", "error", "-y", "-i", joined, "-i", vo_mp3, "-i", bed,
        "-filter_complex",
        f"[0:v]subtitles={ass}:fontsdir={fontsdir},format=yuv420p[v];"
        f"[1:a]aresample=44100,apad=pad_dur=0.5[vo];[2:a]volume=0.13[m];"
        f"[vo][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out_mp4)
    return total


def strip(mp4, out, n=6):
    d = media_duration(mp4)
    frames = [frame_at(mp4, d * (i + 0.5) / n, 300) for i in range(n)]
    s = Image.new("RGB", (300 * n, frames[0].height))
    for i, f in enumerate(frames): s.paste(f, (300 * i, 0))
    s.save(out, quality=82)


# ---------------------------------------------------------------- footage-first mode
VET_SYS = ("You vet stock clips for TidyHaus, a faceless UK 'oddly satisfying cleaning' TikTok account. Each "
           "contact-sheet row (#0, #1, ...) is 4 frames across one clip. For EVERY row say exactly what is "
           "happening and whether it is genuinely satisfying cleaning: visible dirt, grime, stains or mess being "
           "removed or tidied (scrubbing, pressure washing, wiping, squeegee, foam, vacuum lines, before→after). "
           "Reject: hand washing, people posing or smiling at camera, faces, abstract bubbles/water, generic "
           "rooms, products sitting still, text overlays, blur, darkness. satisfying_score 1-10 (10 = would stop "
           "the scroll). start_fraction 0-0.8 = where the best action starts.")
VET_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["clips"],
              "properties": {"clips": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False,
                  "required": ["row", "shows", "is_cleaning", "satisfying_score", "start_fraction"],
                  "properties": {"row": {"type": "integer"}, "shows": {"type": "string"},
                                 "is_cleaning": {"type": "boolean"}, "satisfying_score": {"type": "number"},
                                 "start_fraction": {"type": "number"}}}}}}
WRITE_SYS = ("You write voiceovers for TidyHaus, a faceless UK oddly-satisfying cleaning TikTok. You get the "
             "clips in order with what each shows. Write ONE short spoken line per clip (4-9 words) that "
             "describes exactly what is on screen in that clip, nothing else. Line 1 is the hook: a curiosity "
             "or bold line that stops the scroll and matches clip 1. Last line: soft CTA like 'Follow for a "
             "satisfying reset every day.' British English, warm and punchy, no claims about products, "
             "no brand names, no made-up facts. You may reorder clips for the best story (hook first, "
             "best reveal near the end). Also give a TikTok title (max 50 chars) and caption (max 150 chars, "
             "3-5 hashtags incl. #ukhome #satisfyingcleaning).")
WRITE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "caption", "lines"],
                "properties": {"title": {"type": "string"}, "caption": {"type": "string"},
                               "lines": {"type": "array", "items": {
                                   "type": "object", "additionalProperties": False,
                                   "required": ["clip", "text"],
                                   "properties": {"clip": {"type": "integer"}, "text": {"type": "string"}}}}}}


class NeedsReview(Exception):
    pass


def manual_picks(plan, wd):
    """Plan carries hand-vetted picks [{clip_id, start_fraction, text, shows}] from review/<slug>/pool.json."""
    slug = f"{plan['id']:03d}-{plan['slug']}"
    pool = {c["id"]: c for c in json.load(open(os.path.join(ROOT, "review", slug, "pool.json")))}
    beats, picks, chosen = [], [], []
    for p in plan["picks"]:
        c = pool[p["clip_id"]]
        picks.append((fetch_clip(c, os.path.join(wd, f"c_{c['id']}.mp4")), p.get("start_fraction", 0.15)))
        beats.append({"text": p["text"], "shows": p.get("shows", "")}); chosen.append(c)
    return beats, picks, chosen, {"title": plan["title"], "caption": plan.get("caption", "")}


def footage_first(plan, wd, exclude):
    """Collect + vet clips, then write a voiceover that matches them. Returns (beats, picks, meta)."""
    if plan.get("picks"):
        return manual_picks(plan, wd)
    pool, paths = [], []
    per_q = max(3, plan.get("pool", 14) // max(1, len(plan["queries"])))
    for q in plan["queries"]:
        for c in pexels_candidates([q], exclude + [x["id"] for x in pool], n=per_q):
            pool.append(c); paths.append(fetch_clip(c, os.path.join(wd, f"c_{c['id']}.mp4")))
    if not pool: raise RuntimeError("no footage found")
    if not os.environ.get("OPENAI_API_KEY") and not OFFLINE:
        # no Astra: publish contact sheets for a human/Claude to vet, then stop
        slug = f"{plan['id']:03d}-{plan['slug']}"
        rd = os.path.join(ROOT, "review", slug); os.makedirs(rd, exist_ok=True)
        for start in range(0, len(pool), 6):
            contact_sheet(start, pool[start:start + 6], paths[start:start + 6],
                          os.path.join(rd, f"sheet-{start:02d}.jpg"))
        json.dump(pool, open(os.path.join(rd, "pool.json"), "w"), indent=1)
        raise NeedsReview(f"contact sheets written to review/{slug}")
    vetted = []
    for start in range(0, len(pool), 6):  # sheets of 6 rows
        chunk, cpaths = pool[start:start + 6], paths[start:start + 6]
        sheet = contact_sheet(start, chunk, cpaths, os.path.join(wd, f"vet{start}.jpg"))
        v = astra(VET_SYS, ["Rows in this sheet:", {"image": sheet}], VET_SCHEMA, "vet")
        if v is None: raise RuntimeError("Astra is required for footage-first videos (OPENAI_API_KEY)")
        for r in v["clips"]:
            k = start + r["row"]
            if 0 <= r["row"] < len(chunk) and r["is_cleaning"] and r["satisfying_score"] >= 6:
                vetted.append({**r, "i": k})
    vetted.sort(key=lambda r: -r["satisfying_score"])
    want = plan.get("clips", 6)
    vetted = vetted[:want]
    log("vetted", len(vetted), "of", len(pool))
    if len(vetted) < 4: raise RuntimeError(f"only {len(vetted)} usable cleaning clips")
    desc = "\n".join(f"Clip {n}: {r['shows']}" for n, r in enumerate(vetted))
    w = astra(WRITE_SYS, [f"Theme: {plan['title']}\n{desc}"], WRITE_SCHEMA, "script")
    if w is None: raise RuntimeError("Astra script step failed")
    beats, picks, used = [], [], []
    for ln in w["lines"]:
        if not (0 <= ln["clip"] < len(vetted)) or ln["clip"] in used: continue
        r = vetted[ln["clip"]]; used.append(ln["clip"])
        beats.append({"text": ln["text"].strip(), "shows": r["shows"]})
        picks.append((paths[r["i"]], r["start_fraction"]))
    chosen = [pool[vetted[u]["i"]] for u in used]
    return beats, picks, chosen, w


def make_footage_first(plan, slug, wd):
    exclude, best = [], None
    for attempt in range(2):
        beats, picks, chosen, w = footage_first(plan, wd, exclude)
        plan2 = {**plan, "beats": beats, "title": w["title"]}
        script = " ".join(b["text"] for b in beats)
        vo = os.path.join(wd, f"vo{attempt}.mp3")
        words = voice(script, vo)
        out = os.path.join(VIDEOS, f"{slug}.mp4")
        total = render(plan2, words, vo, picks, wd, out)
        stp = os.path.join(VIDEOS, f"{slug}-strip.jpg"); strip(out, stp)
        shown = "\n".join(f"{i+1}. says \"{b['text']}\" over: {b['shows']}" for i, b in enumerate(beats))
        review = astra(REVIEW_SYS + " Also fail it if any line does not match its footage.",
                       [f"Title: {w['title']}\nBeats:\n{shown}\nCaption: {w['caption']}\nDuration: {total:.1f}s",
                        {"image": stp}], REVIEW_SCHEMA, "review")
        score = review["score"] if review else None
        log("attempt", attempt, "score", score)
        best = {"score": score, "review": review, "clips": chosen, "duration": round(total, 2),
                "title": w["title"], "caption": (review or {}).get("improved_caption") or w["caption"],
                "script": script}
        if score is None or score >= PASS_SCORE: break
        exclude += [c["id"] for c in chosen]
    return best



def _endcard(plan, out):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import endcard
    part = plan.get("part")
    nxt = plan.get("next") or (f"FOR PART {int(part) + 1}" if str(part).isdigit() else "FOR THE NEXT PART")
    endcard.add_endcard(out, "LIKE + FOLLOW", nxt)

# ---------------------------------------------------------------- storytime series mode
def banner_png(series, part, out):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f1 = ImageFont.truetype(FONT_BLACK, 74); f2 = ImageFont.truetype(FONT_BLACK, 58)
    t1 = series.upper(); t2 = f"PART {part}"
    w1 = d.textlength(t1, font=f1); w2 = d.textlength(t2, font=f2)
    y = 230
    d.rounded_rectangle([W/2 - w1/2 - 36, y, W/2 + w1/2 + 36, y + 108], radius=26, fill=(255, 255, 255, 240))
    d.text((W/2, y + 54), t1, font=f1, fill=(20, 20, 20), anchor="mm")
    d.rounded_rectangle([W/2 - w2/2 - 30, y + 128, W/2 + w2/2 + 30, y + 214], radius=22, fill=(245, 217, 102, 245))
    d.text((W/2, y + 171), t2, font=f2, fill=(20, 20, 20), anchor="mm")
    im.save(out)


def background_clips(plan, wd):
    """Background footage: clip ids from review pools (pb...), or generated clips (gen/...)."""
    pools = {}
    for f in glob.glob(os.path.join(ROOT, "review", "*", "pool.json")):
        for c in json.load(open(f)): pools[c["id"]] = c
    out = []
    for cid in plan["background"]:
        if cid.startswith("gen/"):
            out.append(os.path.join(ROOT, cid))
        else:
            out.append(fetch_clip(pools[cid], os.path.join(wd, f"c_{cid}.mp4")))
    return out


def make_story(plan, slug, wd):
    raw = os.path.join(wd, "vo_raw.mp3")
    os.environ["VOICE_SPEED"] = str(plan.get("voice_speed", 1.15))
    words = voice(plan["script"], raw)
    os.environ.pop("VOICE_SPEED", None)
    tempo = plan.get("tempo", 1.12)
    vo = os.path.join(wd, "vo.mp3")
    # speed up + trim long pauses, keeping word timings in step
    sh(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-af", f"atempo={tempo}", vo])
    words = [(w, a / tempo, b / tempo) for w, a, b in words]
    total = media_duration(vo) + 0.4
    clips = background_clips(plan, wd)
    seg_len = plan.get("cut_every", 2.2)
    n = int(math.ceil(total / seg_len))
    offsets = {c: 0.0 for c in clips}
    segs = []
    for k in range(n):
        src = clips[k % len(clips)]
        dur = min(seg_len, total - k * seg_len)
        if dur <= 0.05: break
        cd = media_duration(src)
        ss = offsets[src] % max(0.1, cd - dur - 0.1) if cd > dur + 0.2 else 0
        offsets[src] = ss + dur
        seg = os.path.join(wd, f"seg{k:02d}.mp4")
        if plan.get("split"):
            src2 = clips[(k + 1) % len(clips)]
            cd2 = media_duration(src2)
            ss2 = (ss + cd2 / 2) % max(0.1, cd2 - dur - 0.1) if cd2 > dur + 0.2 else 0
            hh = H // 2
            sh(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ss:.2f}", "-stream_loop", "-1", "-i", src,
                "-ss", f"{ss2:.2f}", "-stream_loop", "-1", "-i", src2, "-t", f"{dur:.3f}", "-filter_complex",
                f"[0:v]scale={W}:{hh}:force_original_aspect_ratio=increase,crop={W}:{hh},fps={FPS}[a];"
                f"[1:v]scale={W}:{hh}:force_original_aspect_ratio=increase,crop={W}:{hh},fps={FPS}[b];"
                f"[a][b]vstack,eq=contrast=1.08:saturation=1.15,format=yuv420p[v]", "-map", "[v]", "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-r", str(FPS), seg])
        else:
            sh(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{ss:.2f}", "-stream_loop", "-1", "-i", src,
                "-t", f"{dur:.3f}", "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"fps={FPS},eq=contrast=1.08:saturation=1.15,format=yuv420p", "-an", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "19", "-r", str(FPS), seg])
        segs.append(seg)
    lst = os.path.join(wd, "segs.txt"); open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    joined = os.path.join(wd, "joined.mp4")
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
    ass = os.path.join(wd, "caps.ass"); write_ass(words, ass)
    if plan.get("title"):
        # animated title card over the first ~2s: episode title pops in big, then fades
        t = re.sub(r"[{}\\]", "", plan["title"]).upper()
        ws, lines, cur = t.split(), [], ""
        for w_ in ws:  # manual wrap, ~14 chars a line
            if len((cur + " " + w_).strip()) > 14 and cur: lines.append(cur); cur = w_
            else: cur = (cur + " " + w_).strip()
        lines.append(cur); t = "\\N".join(lines)
        ev = (f"Dialogue: 1,0:00:00.00,0:00:02.40,Title,,0,0,0,,{{\\pos({W//2},760)\\fad(0,250)"
              f"\\t(0,180,\\fscx112\\fscy112)\\t(180,360,\\fscx100\\fscy100)}}{t}\n")
        txt = open(ass).read().replace("[Events]", "[Events]", 1)
        txt = txt.replace("Style: Cap,", "Style: Title,Inter Display Black,118,&H0040D6FF,&H0040D6FF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,9,4,5,70,70,0\nStyle: Cap,", 1)
        open(ass, "w").write(txt + ev)
    ban = os.path.join(wd, "banner.png"); banner_png(plan["series"], plan["part"], ban)
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, total)
    out = os.path.join(VIDEOS, f"{slug}.mp4"); tmp = out + ".tmp.mp4"
    sh(["ffmpeg", "-loglevel", "error", "-y", "-i", joined, "-i", ban, "-i", vo, "-i", bed,
        "-filter_complex",
        f"[0:v][1:v]overlay=0:0[b];[b]subtitles={ass}:fontsdir={os.path.dirname(FONT_BLACK)},format=yuv420p[v];"
        f"[2:a]aresample=44100,apad=pad_dur=0.6[vo];[3:a]volume=0.10[m];"
        f"[vo][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    _endcard(plan, out)
    stp = os.path.join(VIDEOS, f"{slug}-strip.jpg"); strip(out, stp)
    review = astra(REVIEW_SYS + " This is a part of a comedic storytime series told over satisfying "
                   "pressure-washing footage: judge the story hook, comedy, cliffhanger and pacing; the footage "
                   "does not need to match the words.",
                   [f"Series: {plan['series']} part {plan['part']}\nScript: {plan['script']}\n"
                    f"Caption: {plan.get('caption','')}\nDuration: {total:.1f}s", {"image": stp}],
                   REVIEW_SCHEMA, "review")
    return {"score": review["score"] if review else None, "review": review, "duration": round(total, 2),
            "title": f"{plan['series']} part {plan['part']}",
            "caption": (review or {}).get("improved_caption") or plan.get("caption", ""),
            "script": plan["script"], "clips": [{"id": c} for c in plan["background"]]}


# ---------------------------------------------------------------- would-you-rather mode
RED, BLUE = (226, 61, 61), (45, 108, 223)


def _fit(d, text, font_path, maxw, maxh, start=96):
    size = start
    while size > 40:
        f = ImageFont.truetype(font_path, size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=f) <= maxw: cur = t
            else: lines.append(cur); cur = w
        lines.append(cur)
        if len(lines) * size * 1.15 <= maxh: return f, lines
        size -= 6
    return f, lines


def wyr_frame(red, blue, title, center=None, out=None, dim=None):
    im = Image.new("RGB", (W, H), RED); d = ImageDraw.Draw(im)
    d.rectangle([0, H // 2, W, H], fill=BLUE)
    for i, (txt, y0) in enumerate(((red, 0), (blue, H // 2))):
        f, lines = _fit(d, txt, FONT_BLACK, W - 200, H // 2 - 380)
        lh = f.size * 1.15; y = y0 + H // 4 - lh * len(lines) / 2 + (60 if i == 0 else -20)
        for ln in lines:
            d.text((W / 2, y + lh / 2), ln, font=f, fill="white", anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0)); y += lh
    tf = ImageFont.truetype(FONT_BLACK, 56)
    d.rounded_rectangle([W/2 - d.textlength(title, font=tf)/2 - 34, 150, W/2 + d.textlength(title, font=tf)/2 + 34, 250],
                        radius=50, fill="white")
    d.text((W / 2, 200), title, font=tf, fill=(20, 20, 20), anchor="mm")
    r = 120
    d.ellipse([W/2 - r, H/2 - r, W/2 + r, H/2 + r], fill="white", outline=(20, 20, 20), width=8)
    c = center or "OR"
    d.text((W / 2, H / 2), c, font=ImageFont.truetype(FONT_BLACK, 110 if len(c) < 3 else 64),
           fill=(20, 20, 20), anchor="mm")
    if dim:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
        od.text((W / 2, H - 260), dim, font=ImageFont.truetype(FONT_BLACK, 64), fill="white", anchor="mm",
                stroke_width=5, stroke_fill=(0, 0, 0))
        im.paste(ov, (0, 0), ov)
    im.save(out); return out


def tone(path, dur, freq=880, vol=0.4):
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
        f"sine=frequency={freq}:duration={dur}", "-af", f"volume={vol},afade=t=out:st={max(0, dur-0.08)}:d=0.08",
        "-ar", "44100", "-ac", "1", path])


def silence(path, dur):
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono", "-t", f"{dur}", path])


def make_wyr(plan, slug, wd):
    title = plan.get("title_card", "WOULD YOU RATHER?")
    vis, auds, script = [], [], []
    def add(img, dur, audio):
        vis.append((img, dur)); auds.append(audio)
    # intro hook
    intro_txt = plan["intro"]
    a = os.path.join(wd, "intro.mp3"); voice(intro_txt, a); d0 = media_duration(a)
    add(wyr_frame(plan["intro_red"], plan["intro_blue"], title, out=os.path.join(wd, "intro.png")), d0, a)
    script.append(intro_txt)
    for i, q in enumerate(plan["questions"]):
        line = f"Would you rather {q['red']}... or {q['blue']}?"
        a = os.path.join(wd, f"q{i}.mp3"); voice(line, a); dq = media_duration(a)
        add(wyr_frame(q["red"], q["blue"], title, center="OR", out=os.path.join(wd, f"q{i}.png")), dq + 0.15, a)
        for n in (3, 2, 1):
            t = os.path.join(wd, f"t{i}{n}.wav"); tone(t, 0.12, 880 if n > 1 else 1320)
            s = os.path.join(wd, f"t{i}{n}s.wav"); silence(s, 0.68)
            ts = os.path.join(wd, f"t{i}{n}c.wav")
            sh(["ffmpeg", "-loglevel", "error", "-y", "-i", t, "-i", s, "-filter_complex", "concat=n=2:v=0:a=1", ts])
            add(wyr_frame(q["red"], q["blue"], title, center=str(n), out=os.path.join(wd, f"q{i}n{n}.png")), 0.8, ts)
        script.append(line)
    a = os.path.join(wd, "outro.mp3"); voice(plan["outro"], a)
    add(wyr_frame(plan["intro_red"], plan["intro_blue"], title, center="?", dim="COMMENT YOUR PICKS BELOW",
                  out=os.path.join(wd, "outro.png")), media_duration(a) + 0.4, a)
    script.append(plan["outro"])
    # video: stills with durations; audio: concatenated clips padded to each still's duration
    lst = os.path.join(wd, "v.txt")
    open(lst, "w").write("".join(f"file '{p}'\nduration {d:.3f}\n" for p, d in vis) + f"file '{vis[-1][0]}'\n")
    padded = []
    for k, ((p, d), au) in enumerate(zip(vis, auds)):
        o = os.path.join(wd, f"pa{k:03d}.wav")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-i", au, "-af", f"aresample=44100,apad=whole_dur={d:.3f}",
            "-ac", "1", "-t", f"{d:.3f}", o])
        padded.append(o)
    al = os.path.join(wd, "a.txt"); open(al, "w").write("".join(f"file '{p}'\n" for p in padded))
    voice_track = os.path.join(wd, "voice.wav")
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", al, voice_track])
    total = sum(d for _, d in vis)
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, total)
    out = os.path.join(VIDEOS, f"{slug}.mp4"); tmp = out + ".tmp.mp4"
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", voice_track, "-i", bed,
        "-filter_complex", f"[0:v]fps={FPS},format=yuv420p[v];[2:a]volume=0.10[m];"
        f"[1:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    stp = os.path.join(VIDEOS, f"{slug}-strip.jpg"); strip(out, stp)
    return {"score": None, "review": None, "duration": round(total, 2), "title": plan["title"],
            "caption": plan.get("caption", ""), "script": " ".join(script), "clips": []}


# ---------------------------------------------------------------- group-chat story mode
def chat_frame(plan, msgs, out, typing=None):
    """Generic messenger look (own design, not any real app's UI)."""
    im = Image.new("RGB", (W, H), (236, 229, 221)); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 300], fill=(42, 46, 56))
    d.ellipse([60, 150, 180, 270], fill=(181, 101, 74))
    d.text((120, 210), plan["chat_icon"], font=ImageFont.truetype(FONT_BLACK, 54), fill="white", anchor="mm")
    d.text((210, 185), plan["chat_name"], font=ImageFont.truetype(FONT_BLACK, 50), fill="white")
    d.text((210, 245), plan.get("chat_sub", ""), font=ImageFont.truetype(FONT_BOLD, 32), fill=(190, 195, 205))
    fb = ImageFont.truetype(FONT_BOLD, 44); fn = ImageFont.truetype(FONT_BLACK, 30)
    blocks = []
    for m in msgs:
        me = m["from"] == plan.get("me")
        words, lines, cur = m["text"].split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=fb) <= 700: cur = t
            else: lines.append(cur); cur = w
        lines.append(cur)
        bw = max(d.textlength(l, font=fb) for l in lines) + 60
        bh = len(lines) * 56 + (40 if me else 82)
        blocks.append((m, me, lines, bw, bh))
    if typing: blocks.append(({"from": typing, "text": ""}, typing == plan.get("me"), ["• • •"], 170, 130))
    total_h = sum(b[4] + 24 for b in blocks)
    y = max(340, H - 220 - total_h)
    for m, me, lines, bw, bh in blocks:
        x0 = W - 60 - bw if me else 60
        col = (247, 224, 200) if me else (255, 255, 255)
        d.rounded_rectangle([x0, y, x0 + bw, y + bh], radius=36, fill=col)
        ty = y + 20
        if not me:
            d.text((x0 + 30, ty), m["from"], font=fn, fill=plan["colours"].get(m["from"], "#B5654A")); ty += 42
        for l in lines:
            d.text((x0 + 30, ty), l, font=fb, fill=(25, 25, 25)); ty += 56
        y += bh + 24
    if plan.get("series"):
        f = ImageFont.truetype(FONT_BLACK, 44); t = f"{plan['series'].upper()} · PART {plan['part']}"
        tw = d.textlength(t, font=f)
        d.rounded_rectangle([W/2 - tw/2 - 30, 330, W/2 + tw/2 + 30, 400], radius=34, fill=(245, 217, 102))
        d.text((W/2, 365), t, font=f, fill=(20, 20, 20), anchor="mm")
    im.save(out); return out


def make_chat(plan, slug, wd):
    vis, auds, shown = [], [], []
    voices = plan.get("voices", {})
    vis.append((chat_frame(plan, [], os.path.join(wd, "c000.png")), 0.6)); s0 = os.path.join(wd, "s0.wav"); silence(s0, 0.6); auds.append(s0)
    for i, m in enumerate(plan["messages"]):
        vis.append((chat_frame(plan, shown[-7:], os.path.join(wd, f"t{i:03d}.png"), typing=m["from"]), 0.45))
        st = os.path.join(wd, f"st{i}.wav"); silence(st, 0.45); auds.append(st)
        shown.append(m)
        a = os.path.join(wd, f"m{i:03d}.mp3")
        global VOICE
        old = VOICE; VOICE = voices.get(m["from"], old)
        voice(m["text"], a); VOICE = old
        ping = os.path.join(wd, f"p{i}.wav"); tone(ping, 0.09, 1568, 0.25)
        ma = os.path.join(wd, f"ma{i}.wav")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-i", ping, "-i", a, "-filter_complex",
            "[1:a]aresample=44100,aformat=channel_layouts=mono[v];[0:a][v]concat=n=2:v=0:a=1", ma])
        vis.append((chat_frame(plan, shown[-7:], os.path.join(wd, f"c{i:03d}.png")), media_duration(ma) + 0.15))
        auds.append(ma)
    lst = os.path.join(wd, "v.txt")
    open(lst, "w").write("".join(f"file '{p}'\nduration {d:.3f}\n" for p, d in vis) + f"file '{vis[-1][0]}'\n")
    padded = []
    for k, ((p, d), au) in enumerate(zip(vis, auds)):
        o = os.path.join(wd, f"pa{k:03d}.wav")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-i", au, "-af", f"aresample=44100,apad=whole_dur={d:.3f}",
            "-ac", "1", "-t", f"{d:.3f}", o]); padded.append(o)
    al = os.path.join(wd, "a.txt"); open(al, "w").write("".join(f"file '{p}'\n" for p in padded))
    vt = os.path.join(wd, "voice.wav")
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", al, vt])
    total = sum(d for _, d in vis)
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, total)
    out = os.path.join(VIDEOS, f"{slug}.mp4"); tmp = out + ".tmp.mp4"
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", vt, "-i", bed,
        "-filter_complex", f"[0:v]fps={FPS},format=yuv420p[v];[2:a]volume=0.08[m];"
        f"[1:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    _endcard(plan, out)
    strip(out, os.path.join(VIDEOS, f"{slug}-strip.jpg"))
    return {"score": None, "review": None, "duration": round(total, 2), "title": plan["title"],
            "caption": plan.get("caption", ""), "script": " | ".join(f"{m['from']}: {m['text']}" for m in plan["messages"]),
            "clips": []}


# ---------------------------------------------------------------- quiz mode
def quiz_frame(q, title, out, n=None, reveal=False, qnum=None):
    im = Image.new("RGB", (W, H), (32, 36, 44)); d = ImageDraw.Draw(im)
    tf = ImageFont.truetype(FONT_BLACK, 52)
    d.rounded_rectangle([W/2 - d.textlength(title, font=tf)/2 - 34, 150, W/2 + d.textlength(title, font=tf)/2 + 34, 245],
                        radius=48, fill=(245, 217, 102))
    d.text((W/2, 197), title, font=tf, fill=(20, 20, 20), anchor="mm")
    if qnum: d.text((W/2, 330), qnum, font=ImageFont.truetype(FONT_BOLD, 44), fill=(190, 195, 205), anchor="mm")
    f, lines = _fit(d, q["q"], FONT_BLACK, W - 160, 420, 84)
    y = 400
    for ln in lines:
        d.text((W/2, y), ln, font=f, fill="white", anchor="ma"); y += f.size * 1.15
    y = max(y + 60, 860)
    fo = ImageFont.truetype(FONT_BLACK, 56)
    for i, opt in enumerate(q["options"]):
        letter = "ABC"[i]
        right = reveal and i == q["answer"]
        wrong = reveal and i != q["answer"]
        col = (76, 175, 80) if right else ((70, 74, 84) if wrong else (255, 255, 255))
        txtc = "white" if (right or wrong) else (20, 20, 20)
        d.rounded_rectangle([90, y, W - 90, y + 150], radius=40, fill=col)
        d.text((150, y + 75), f"{letter}", font=fo, fill=txtc, anchor="lm")
        ff, ls = _fit(d, opt, FONT_BOLD, W - 360, 130, 52)
        d.text((240, y + 75), " ".join(ls), font=ff, fill=txtc, anchor="lm")
        y += 185
    if n is not None:
        r = 90; cy = y + 120
        d.ellipse([W/2 - r, cy - r, W/2 + r, cy + r], fill=(226, 61, 61))
        d.text((W/2, cy), str(n), font=ImageFont.truetype(FONT_BLACK, 100), fill="white", anchor="mm")
    if reveal and q.get("why"):
        ff, ls = _fit(d, q["why"], FONT_BOLD, W - 160, 200, 46)
        yy = y + 40
        for l in ls:
            d.text((W/2, yy), l, font=ff, fill=(220, 224, 230), anchor="ma"); yy += ff.size * 1.2
    im.save(out); return out


def make_quiz(plan, slug, wd):
    title = plan.get("title_card", "CLEANING QUIZ")
    vis, auds, script = [], [], []
    a = os.path.join(wd, "intro.mp3"); voice(plan["intro"], a)
    vis.append((quiz_frame({"q": plan["intro_card"], "options": []}, title, os.path.join(wd, "i.png")), media_duration(a)))
    auds.append(a); script.append(plan["intro"])
    for i, q in enumerate(plan["questions"]):
        qn = f"QUESTION {i+1}/{len(plan['questions'])}"
        line = q["q"] + " " + ". ".join(f"{'ABC'[k]}, {o}" for k, o in enumerate(q["options"])) + "."
        a = os.path.join(wd, f"q{i}.mp3"); voice(line, a)
        vis.append((quiz_frame(q, title, os.path.join(wd, f"q{i}.png"), qnum=qn), media_duration(a) + 0.1)); auds.append(a)
        for n in (3, 2, 1):
            t = os.path.join(wd, f"t{i}{n}.wav"); tone(t, 0.12, 880 if n > 1 else 1320)
            tc = os.path.join(wd, f"tc{i}{n}.wav")
            sh(["ffmpeg", "-loglevel", "error", "-y", "-i", t, "-af", "apad=whole_dur=0.8", "-t", "0.8", tc])
            vis.append((quiz_frame(q, title, os.path.join(wd, f"q{i}n{n}.png"), n=n, qnum=qn), 0.8)); auds.append(tc)
        rv = f"It's {'ABC'[q['answer']]}. {q.get('why','')}"
        a = os.path.join(wd, f"r{i}.mp3"); voice(rv, a)
        vis.append((quiz_frame(q, title, os.path.join(wd, f"r{i}.png"), reveal=True, qnum=qn), media_duration(a) + 0.3))
        auds.append(a); script += [line, rv]
    a = os.path.join(wd, "outro.mp3"); voice(plan["outro"], a)
    vis.append((quiz_frame({"q": plan["outro_card"], "options": []}, title, os.path.join(wd, "o.png")), media_duration(a) + 0.4))
    auds.append(a); script.append(plan["outro"])
    lst = os.path.join(wd, "v.txt")
    open(lst, "w").write("".join(f"file '{p}'\nduration {d:.3f}\n" for p, d in vis) + f"file '{vis[-1][0]}'\n")
    padded = []
    for k, ((p, d), au) in enumerate(zip(vis, auds)):
        o = os.path.join(wd, f"pa{k:03d}.wav")
        sh(["ffmpeg", "-loglevel", "error", "-y", "-i", au, "-af", f"aresample=44100,apad=whole_dur={d:.3f}",
            "-ac", "1", "-t", f"{d:.3f}", o]); padded.append(o)
    al = os.path.join(wd, "a.txt"); open(al, "w").write("".join(f"file '{p}'\n" for p in padded))
    vt = os.path.join(wd, "voice.wav")
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", al, vt])
    total = sum(d for _, d in vis)
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, total)
    out = os.path.join(VIDEOS, f"{slug}.mp4"); tmp = out + ".tmp.mp4"
    sh(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", vt, "-i", bed,
        "-filter_complex", f"[0:v]fps={FPS},format=yuv420p[v];[2:a]volume=0.08[m];"
        f"[1:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    strip(out, os.path.join(VIDEOS, f"{slug}-strip.jpg"))
    return {"score": None, "review": None, "duration": round(total, 2), "title": plan["title"],
            "caption": plan.get("caption", ""), "script": " ".join(script), "clips": []}


# ---------------------------------------------------------------- animated games
def make_animated(plan, slug, wd):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import anim
    out = os.path.join(VIDEOS, f"{slug}.mp4")
    bed = os.path.join(wd, "bed.wav"); music_bed(bed, 240)
    fn = anim.wyr_video if plan["mode"] == "wyr" else anim.quiz_video
    global VOICE
    old = VOICE; VOICE = plan.get("voice", "nPczCjzI2devNBz1zQrb")  # Brian for games
    try:
        total = fn(plan, wd, voice, media_duration, out, bed)
    finally:
        VOICE = old
    strip(out, os.path.join(VIDEOS, f"{slug}-strip.jpg"))
    return {"score": None, "review": None, "duration": round(total, 2), "title": plan["title"],
            "caption": plan.get("caption", ""), "script": "", "clips": []}


def make_mirror(plan, slug, wd):
    """Spoken monologue, one picture per key word (pipeline/mirror.py)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mirror
    out = os.path.join(VIDEOS, f"{slug}.mp4")
    global VOICE
    old, olds = VOICE, os.environ.get("VOICE_SPEED")
    VOICE = plan.get("voice", "onwK4e9ZLuTAKqWW03F9")  # Daniel narrates
    os.environ["VOICE_SPEED"] = str(plan.get("voice_speed", 1.0))
    try:
        total = mirror.mirror_video(plan, wd, voice, media_duration, http, out, OFFLINE)
    finally:
        VOICE = old
        if olds is None: os.environ.pop("VOICE_SPEED", None)
        else: os.environ["VOICE_SPEED"] = olds
    strip(out, os.path.join(VIDEOS, f"{slug}-strip.jpg"))
    return {"score": None, "review": None, "duration": round(total, 2), "title": plan["title"],
            "caption": plan.get("caption", ""), "script": plan["script"], "clips": []}


# ---------------------------------------------------------------- main
def make(plan_path):
    plan = json.load(open(plan_path))
    slug = f"{plan['id']:03d}-{plan['slug']}"
    wd = os.path.join(WORK, slug); os.makedirs(wd, exist_ok=True)
    log("plan", slug)
    if "beats" not in plan:
        best = {"story": make_story, "wyr": make_animated, "chat": make_chat, "quiz": make_animated, "mirror": make_mirror}.get(plan.get("mode"), make_footage_first)(plan, slug, wd)
        out = os.path.join(VIDEOS, f"{slug}.mp4")
        frame_at(out, 0.6, 1080).save(os.path.join(VIDEOS, f"{slug}-cover.jpg"), quality=88)
        res = {"id": plan["id"], "slug": slug, "title": best["title"], "video": f"videos/{slug}.mp4",
               "strip": f"videos/{slug}-strip.jpg", "caption": best["caption"], "script": best["script"],
               "score": best["score"], "feedback": (best["review"] or {}).get("feedback"),
               "duration": best["duration"], "product": plan.get("product", ""),
               "credits": [{"clip_id": c["id"], "by": c.get("credit"), "url": c.get("url")} for c in best["clips"]],
               "status": "passed" if (best["score"] is not None and best["score"] >= PASS_SCORE) else "failed"}
        os.makedirs(RESULTS, exist_ok=True)
        json.dump(res, open(os.path.join(RESULTS, f"{slug}.json"), "w"), indent=1)
        shutil.rmtree(wd, ignore_errors=True)
        log("done", slug, res["status"], res["score"])
        return res
    vo = os.path.join(wd, "vo.mp3")
    script = " ".join(b["text"] for b in plan["beats"])
    words = voice(script, vo)
    used, best = [], None
    for attempt in range(2):
        cands_per_beat, paths_per_beat, sheets = [], [], []
        for bi, b in enumerate(plan["beats"]):
            cands = pexels_candidates(b["queries"], used)
            if not cands: raise RuntimeError(f"no footage for beat {bi}: {b['queries']}")
            paths = [fetch_clip(c, os.path.join(wd, f"c_{c['id']}.mp4")) for c in cands]
            cands_per_beat.append(cands); paths_per_beat.append(paths)
            sheets.append(contact_sheet(bi, cands, paths, os.path.join(wd, f"sheet{bi}.jpg")))
        parts = [f"Video: {plan['title']}\nBeats:"]
        for bi, b in enumerate(plan["beats"]):
            parts.append(f"Beat {bi}: \"{b['text']}\" — candidates below")
            parts.append({"image": sheets[bi]})
        direction = astra(DIRECT_SYS, parts, DIRECT_SCHEMA, "clip_picks")
        picks, chosen = [], []
        by_beat = {p["beat"]: p for p in (direction or {}).get("picks", [])}
        for bi in range(len(plan["beats"])):
            p = by_beat.get(bi, {"clip": 0, "start_fraction": 0.15})
            k = min(max(0, p["clip"]), len(paths_per_beat[bi]) - 1)
            picks.append((paths_per_beat[bi][k], p["start_fraction"]))
            chosen.append(cands_per_beat[bi][k])
        out = os.path.join(VIDEOS, f"{slug}.mp4")
        total = render(plan, words, vo, picks, wd, out)
        stp = os.path.join(VIDEOS, f"{slug}-strip.jpg"); strip(out, stp)
        review = astra(REVIEW_SYS, [f"Title: {plan['title']}\nVoiceover: {script}\nCurrent caption: "
                                    f"{plan.get('caption','')}\nDuration: {total:.1f}s", {"image": stp}],
                       REVIEW_SCHEMA, "review")
        score = review["score"] if review else None
        log("attempt", attempt, "score", score)
        best = {"score": score, "review": review, "clips": chosen, "duration": round(total, 2)}
        if score is None or score >= PASS_SCORE: break
        used += [c["id"] for c in chosen]
    frame_at(out, 0.6, 1080).save(os.path.join(VIDEOS, f"{slug}-cover.jpg"), quality=88)
    res = {"id": plan["id"], "slug": slug, "title": plan["title"],
           "video": f"videos/{slug}.mp4", "strip": f"videos/{slug}-strip.jpg",
           "caption": (best["review"] or {}).get("improved_caption") or plan.get("caption", ""),
           "score": best["score"], "feedback": (best["review"] or {}).get("feedback"),
           "duration": best["duration"], "product": plan.get("product", ""),
           "credits": [{"clip_id": c["id"], "by": c.get("credit"), "url": c.get("url")} for c in best["clips"]],
           "status": "passed" if (best["score"] is None or best["score"] >= PASS_SCORE) else "failed"}
    os.makedirs(RESULTS, exist_ok=True)
    json.dump(res, open(os.path.join(RESULTS, f"{slug}.json"), "w"), indent=1)
    shutil.rmtree(wd, ignore_errors=True)
    log("done", slug, res["status"], res["score"])
    return res


if __name__ == "__main__":
    os.makedirs(VIDEOS, exist_ok=True); os.makedirs(RESULTS, exist_ok=True)
    targets = sys.argv[1:] or sorted(glob.glob(os.path.join(PLANS, "*.json")))
    failed = 0
    for p in targets:
        plan = json.load(open(p))
        slug = f"{plan['id']:03d}-{plan['slug']}"
        if os.path.exists(os.path.join(RESULTS, f"{slug}.json")) and not os.environ.get("FORCE"):
            continue
        try:
            make(p)
        except NeedsReview as e:
            log("REVIEW", slug, str(e))
        except Exception as e:
            failed += 1
            log("FAILED", slug, repr(e))
            os.makedirs(RESULTS, exist_ok=True)
            json.dump({"slug": slug, "error": repr(e)[:800]}, open(os.path.join(RESULTS, f"_error-{slug}.json"), "w"), indent=1)
    sys.exit(0)
