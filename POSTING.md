# Posting log and queue (source of truth for what has ACTUALLY gone out)

## Actually published on TikTok (checked in Metricool 2026-12-25)
Driveway War 1-10, 14, 15, 16 (11, 12, 13 never published: TikTok API spam block 21 Dec; do not backfill)
WYR 1, 2, 3, 5 (Neighbours). Quiz 1, 2, 4.
Everything scheduled from the evening of 22 Dec to 25 Dec 10:23 FAILED: "You have reached your Metricool account limit."
(Driveway 17-27, Spare Key 1 and 2 as first scheduled, WYR 4, 6, 7, 8, quiz 5, 6 never went out.)

## Posting mode (from 2026-12-25)
- 5 posts/day, at least 2 h apart, 09:30-21:30 UK, never :00/:30.
- Story/chat posts use autoPublish FALSE: Metricool pushes a notification to the owner's Metricool app and he taps publish.
  This avoids TikTok's API daily cap (blocked 21 Dec) and keeps the story in order.
- One standalone post per day (WYR or quiz, alternate) uses autoPublish TRUE as a daily test of Metricool auto-publishing.
  If a test shows PUBLISHED, Metricool auto-publish works again: switch every post back to autoPublish true.
- Every run: check yesterday's posts in getScheduledPosts. Anything ERROR or still PENDING after its time = not published.
  Record what really published below and re-queue failed story parts (never skip a story part).

## Queue (next unposted, in order)
- Driveway War: 17 (26 Dec 09:47), 18 (12:13), 19 (17:16), then 20, 21, ... 30 rendered. Write 31+ only when 3 days of buffer remain.
- Spare Key: 1 (25 Dec 19:11, manual), 2 (26 Dec 14:42), then 3 (rendered), write 4+.
- Standalone not yet posted: WYR 9 Boxing Day (26 Dec 19:44 auto test), quiz 7 (25 Dec 16:14 auto test), quiz 8 (draft, 27 Dec 20:17),
  WYR 6 House guests, quiz 3, quiz 5, quiz 6. WYR 4, 7, 8 are Christmas-dated: skip after 27 Dec.

## Retention fix (analytics to 22 Dec: ~650-700 views/video, avg watch 2-7 s of 60 s, 3 followers)
- New story scripts: 80-100 words (30-40 s), shocking line in the first 2 seconds, no "Part N" said before the hook.
- Never post two videos within 2 hours (parts 2-9 posted 2 min apart got ~3 views each).
