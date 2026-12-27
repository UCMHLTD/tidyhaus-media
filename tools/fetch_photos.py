#!/usr/bin/env python3
"""Fetch Pixabay photos for every request in tools/photo_requests/*.json.
Request: {"set": "<name>", "queries": {"<key>": "<search>", ...}}
Saves assets/photos/<set>/<key>.jpg (skips files that already exist), 1280px max, plus credits.json."""
import glob, io, json, os
import requests
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for req in sorted(glob.glob(os.path.join(ROOT, "tools", "photo_requests", "*.json"))):
    r = json.load(open(req)); out = os.path.join(ROOT, "assets", "photos", r["set"]); os.makedirs(out, exist_ok=True)
    cred_p = os.path.join(out, "credits.json"); credits = json.load(open(cred_p)) if os.path.exists(cred_p) else {}
    for key, q in r["queries"].items():
        dest = os.path.join(out, f"{key}.jpg")
        if os.path.exists(dest): continue
        try:
            j = requests.get("https://pixabay.com/api/", timeout=60, params={
                "key": os.environ["PIXABAY_API_KEY"], "q": q[:100], "image_type": "photo",
                "safesearch": "true", "order": "popular", "per_page": 5}).json()
            h = j["hits"][0]
            img = Image.open(io.BytesIO(requests.get(h["largeImageURL"], timeout=60).content)).convert("RGB")
            img.thumbnail((1280, 1280)); img.save(dest, quality=88)
            credits[key] = {"query": q, "by": h.get("user"), "url": h.get("pageURL")}
            print("ok", r["set"], key, q)
        except Exception as e:
            print("FAILED", r["set"], key, q, repr(e)[:200])
    json.dump(credits, open(cred_p, "w"), indent=1)
