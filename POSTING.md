# Posting log and queue (source of truth for what has ACTUALLY gone out)

## Actually published on TikTok (checked in Metricool 2026-12-25)
Driveway War 1-10, 14, 15, 16 (11, 12, 13 never published: TikTok API spam block 21 Dec; do not backfill)
WYR 1, 2, 3, 5 (Neighbours). Quiz 1, 2, 4.
Everything scheduled from the evening of 22 Dec to 25 Dec 10:23 FAILED: "You have reached your Metricool account limit."
(Driveway 17-27, Spare Key 1 and 2 as first scheduled, WYR 4, 6, 7, 8, quiz 5, 6 never went out.)

## Checked 2026-12-26 (for 25 Dec)
- 25 Dec: NOTHING published. All 6 posts ERROR "You have reached your Metricool account limit" - including Spare Key 1 with autoPublish FALSE
  (so the limit blocks manual-notification posts too, not just API auto-publish). Quiz 7 auto test FAILED (4th failing day). Owner notified.
- Spare Key 1 re-queued into 26 Dec 14:42 (replacing Spare Key 2, which moves to 27 Dec).

## Posting mode (from 2026-12-25)
- 5 posts/day, at least 2 h apart, 09:30-21:30 UK, never :00/:30.
- Story/chat posts use autoPublish FALSE: Metricool pushes a notification to the owner's Metricool app and he taps publish.
  This avoids TikTok's API daily cap (blocked 21 Dec) and keeps the story in order.
- One standalone post per day (WYR or quiz, alternate) uses autoPublish TRUE as a daily test of Metricool auto-publishing.
  If a test shows PUBLISHED, Metricool auto-publish works again: switch every post back to autoPublish true.
- Every run: check yesterday's posts in getScheduledPosts. Anything ERROR or still PENDING after its time = not published.
  Record what really published below and re-queue failed story parts (never skip a story part).

## Queue (next unposted, in order)
- 26 Dec: DW 17 09:47, DW 18 12:13, SK 1 14:42, DW 19 17:16 (all manual), WYR 9 Boxing Day 19:44 (auto test).
- 27 Dec: DW 20 (chat) 09:47, DW 21 12:13, SK 2 14:42, DW 22 17:16 (manual), quiz 8 20:17 (auto test).
  (Old 20 Dec draft "Grout in 10 seconds" sits at 27 Dec 20:35 as a DRAFT - it will not publish; leave it.)
- Driveway War next: 23, 24 (chat), 25 ... 30 rendered. Write 31+ on the 28 Dec run.
- Spare Key next: 3, 4, 5, 6 (4-6 rendered + frame-checked 26 Dec, ~39-40 s). Write 7+ on about 28-29 Dec.
- Standalone not yet posted: WYR 6 House guests, quiz 3, quiz 5, quiz 6. WYR 4, 7, 8 and quiz 7 are Christmas-dated: skip.
  Next: WYR 6 (28 Dec), quiz 3 (29 Dec), then write new WYR/quiz.

## Retention fix (analytics to 22 Dec: ~650-700 views/video, avg watch 2-7 s of 60 s, 3 followers)
- New story scripts: 80-100 words (30-40 s), shocking line in the first 2 seconds, no "Part N" said before the hook.
- Never post two videos within 2 hours (parts 2-9 posted 2 min apart got ~3 views each).

## Formats in testing
- "mirror" (plans/601, pipeline/mirror.py): Daniel monologue, one picture per key word, red/ink/paper kinetic type. Test render 27 Dec, NOT scheduled; waiting for owner feedback.
