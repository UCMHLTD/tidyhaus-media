import json, os, requests
r = requests.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, timeout=60)
r.raise_for_status()
out = []
os.makedirs("voices", exist_ok=True)
for v in r.json()["voices"]:
    lab = v.get("labels") or {}
    item = {"id": v["voice_id"], "name": v["name"], "labels": lab, "preview": v.get("preview_url")}
    out.append(item)
    if (lab.get("gender") == "male") and v.get("preview_url"):
        a = requests.get(v["preview_url"], timeout=60)
        if a.ok:
            fn = f"voices/{v['name'].split(' ')[0].lower()}-{lab.get('accent','').replace(' ','-')}.mp3"
            open(fn, "wb").write(a.content)
json.dump(out, open("voices/voices.json", "w"), indent=1)
