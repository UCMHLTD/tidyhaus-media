"""Adds an animated 'LIKE + FOLLOW FOR PART N' end card over the last seconds of a video."""
import os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920


def card_png(line1, line2, out):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f1 = ImageFont.truetype(os.path.join(HERE, "fonts", "InterDisplay-Black.otf"), 88)
    f2 = ImageFont.truetype(os.path.join(HERE, "fonts", "InterDisplay-Black.otf"), 64)
    cy = 1500
    w1 = d.textlength(line1, font=f1); w2 = d.textlength(line2, font=f2)
    d.rounded_rectangle([W/2 - w1/2 - 50, cy - 80, W/2 + w1/2 + 50, cy + 60], radius=70, fill=(254, 44, 85, 245))
    d.text((W/2, cy - 10), line1, font=f1, fill="white", anchor="mm")
    d.rounded_rectangle([W/2 - w2/2 - 40, cy + 90, W/2 + w2/2 + 40, cy + 200], radius=55, fill=(255, 255, 255, 245))
    d.text((W/2, cy + 145), line2, font=f2, fill=(20, 20, 20), anchor="mm")
    # heart
    hx, hy = W/2 - w1/2 - 10, cy - 95
    d.ellipse([hx - 40, hy - 30, hx, hy + 10], fill=(254, 44, 85)); d.ellipse([hx - 5, hy - 30, hx + 35, hy + 10], fill=(254, 44, 85))
    d.polygon([(hx - 40, hy - 5), (hx + 35, hy - 5), (hx - 2, hy + 45)], fill=(254, 44, 85))
    im.save(out)


def add_endcard(mp4, line1, line2, secs=3.0):
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4],
                               capture_output=True, text=True).stdout)
    png = mp4 + ".card.png"; card_png(line1, line2, png)
    st = max(0, dur - secs); tmp = mp4 + ".end.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp4, "-loop", "1", "-i", png, "-filter_complex",
                    f"[1:v]format=rgba,fade=t=in:st={st:.2f}:d=0.25:alpha=1[c];"
                    f"[0:v][c]overlay=0:0:enable='gte(t,{st:.2f})':shortest=1,format=yuv420p[v]",
                    "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "copy", "-movflags", "+faststart", tmp], check=True)
    os.replace(tmp, mp4); os.remove(png)


if __name__ == "__main__":
    add_endcard(sys.argv[1], sys.argv[2], sys.argv[3])
