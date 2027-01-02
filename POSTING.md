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

## Checked 2026-12-27 (for 26 Dec)
- 26 Dec: NOTHING published again (5th day). DW 17, 18, 19, SK 1 (manual) and WYR 9 (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 5th day. Last real TikTok post: 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts were rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19 + quiz 3 (auto test).
  Quiz 8 and WYR 9 are Boxing Day-dated: skip.

## Checked 2026-12-28 (for 27 Dec)
- 27 Dec: NOTHING published (6th day). DW 17, 18, 19, SK 1 (manual) and quiz 3 (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 6th day. Last real TikTok post still 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19; WYR 6 House guests 19:44 kept as auto test.
- 29 Dec scheduled: DW 20 (chat), DW 21, SK 2, DW 22 (manual) + quiz 5 19:44 (auto test). No new parts written (buffer ample while nothing publishes).

## Checked 2026-12-29 (for 28 Dec)
- 28 Dec: NOTHING published (7th day). DW 17, 18, 19, SK 1 (manual) and WYR 6 House guests (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 7th day. Last real TikTok post still 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19; quiz 5 19:44 kept as auto test.
- 30 Dec scheduled: DW 20 (chat), DW 21, SK 2, DW 22 (manual) + WYR 6 House guests 19:44 (auto test, re-used since it never published).

## Checked 2026-12-30 (for 29 Dec)
- 29 Dec: NOTHING published (8th day). DW 17, 18, 19, SK 1 (manual) and quiz 5 (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 8th day. Last real TikTok post still 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19; WYR 6 House guests 19:44 kept as auto test.
- 31 Dec scheduled: DW 20 (chat), DW 21, SK 2, DW 22 (manual) + quiz 5 19:44 (auto test). No new parts written.

## Checked 2026-12-31 (for 30 Dec)
- 30 Dec: NOTHING published (9th day). DW 17, 18, 19, SK 1 (manual) and WYR 6 House guests (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 9th day. Last real TikTok post still 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19; quiz 5 19:44 kept as auto test.
- 1 Jan scheduled: DW 20 (chat), DW 21, SK 2, DW 22 (manual) + WYR 6 House guests 19:44 (auto test). No new parts written.

## Checked 2027-01-01 (for 31 Dec)
- 31 Dec: NOTHING published (10th day). DW 17, 18, 19, SK 1 (manual) and quiz 5 (auto test) all ERROR "You have reached your Metricool account limit".
  Auto-publish test failed for the 10th day. Last real TikTok post still 22 Dec 16:11. Owner notified.
- Re-queued: today's pending posts rewritten in place (same times) to DW 17, DW 18, SK 1, DW 19; quiz 5 19:44 as auto test.
- 2 Jan scheduled: DW 20 (chat), DW 21, SK 2, DW 22 (manual) + WYR 6 House guests 19:44 (auto test). No new parts written.

## Checked 2027-01-02 (for 1 Jan)
- 1 Jan: ALL 5 PUBLISHED. DW 17, DW 18, SK 1, DW 19 (manual, owner tapped publish) and quiz 5 (auto test, live at tiktok.com/@tidyhaus.home/video/7725927486399237409).
  Metricool auto-publish WORKS AGAIN (first success since 22 Dec). From now on autoPublish TRUE for every post.
- 2 Jan pending posts (DW 20 chat, DW 21, SK 2, DW 22) switched to autoPublish true; WYR 6 House guests 19:44 already auto.
- 3 Jan scheduled (all auto): DW 23 09:47, DW 24 (chat) 12:13, SK 3 14:42, DW 25 17:16, quiz 9 19:44.
- Quiz 6 retired (voiceover says "Christmas Eve"); quiz 9 = same questions with a new-year intro. Quiz 7/8 are Christmas/Boxing Day: skip.
- Written + rendered today: DW 31, 32, 33 (chat), 34, WYR 10 January reset, quiz 9. Stills checked (part labels, titles, end cards OK).
- Pipeline note: 'rerun-failed-jobs' re-renders at the OLD sha and clashes with newer renders. If a render's commit step fails, trigger workflow_dispatch on main instead.

## Analytics (Sunday 27 Dec, TikTok, 20 videos all from 20-22 Dec)
- Views: first video (20 Dec 21:45) 1909; the 14 others with normal spacing 627-729; the 8 posted 2 min apart on 20 Dec 22:32-22:58 got 2-5; 21 Dec post 0.
- Avg watch 2-15 s, comments 2 in total, followers 3 (flat since 20 Dec). No new data since 22 Dec because nothing has published.
- No format stands out yet (stories, WYR and quizzes all ~650-700). Keep the 30-40 s scripts and 2 h spacing; re-judge once posts go out again.

## Posting mode (from 2026-12-25)
- 5 posts/day, at least 2 h apart, 09:30-21:30 UK, never :00/:30.
- Story/chat posts use autoPublish FALSE: Metricool pushes a notification to the owner's Metricool app and he taps publish.
  This avoids TikTok's API daily cap (blocked 21 Dec) and keeps the story in order.
- One standalone post per day (WYR or quiz, alternate).
- SINCE 2 JAN 2027: auto-publish test passed on 1 Jan, so EVERY post uses autoPublish TRUE (no more manual tap-to-publish).
- Every run: check yesterday's posts in getScheduledPosts. Anything ERROR or still PENDING after its time = not published.
  Record what really published below and re-queue failed story parts (never skip a story part).

## Queue (next unposted, in order)
- 3 Jan: scheduled (see above).
- 4 Jan: DW 26, DW 27 (chat), SK 4, DW 28 + WYR 10 January reset (210).
- Driveway War next after 28: 29, 30 (chat), 31, 32, 33 (chat), 34 rendered. Write 35+ when buffer < 3 days (~5 Jan).
- Spare Key next: 4, 5, 6 rendered. Write 7+ when SK 4 is scheduled (4 Jan run).
- Standalone after WYR 10: a NEW quiz (write it; avoid Christmas wording), then a NEW WYR.
- Old 20 Dec DRAFT "Grout in 10 seconds" (27 Dec 20:35) will not publish; leave it.

## Retention fix (analytics to 22 Dec: ~650-700 views/video, avg watch 2-7 s of 60 s, 3 followers)
- New story scripts: 80-100 words (30-40 s), shocking line in the first 2 seconds, no "Part N" said before the hook.
- Never post two videos within 2 hours (parts 2-9 posted 2 min apart got ~3 views each).

## Formats in testing
- "mirror" (plans/601, pipeline/mirror.py): Daniel monologue, one picture per key word, red/ink/paper kinetic type. Test render 27 Dec, NOT scheduled; waiting for owner feedback.
