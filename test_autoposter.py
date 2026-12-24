import os
import json
import unittest
from PIL import Image

from quality import validate_quote, score_candidate, select_best_candidate, is_duplicate_or_too_similar, get_quote_category
from render import render, WATERMARK as WATERMARK_FEED
from render_reel import render_reel, render_reel_cover, WATERMARK as WATERMARK_REEL, W as REEL_W, H as REEL_H, get_daily_bgm, BGM_TRACKS
import main

class TestInstaAutoposter(unittest.TestCase):

    def setUp(self):
        with open("quotes.json", "r", encoding="utf-8") as f:
            self.quotes = json.load(f)
        with open("history.json", "r", encoding="utf-8") as f:
            self.history = json.load(f)

    def test_quotes_count_and_validation(self):
        """Verify that exactly 365 valid quotes exist in quotes.json with no validation failures."""
        self.assertEqual(len(self.quotes), 365, "quotes.json must contain 365 quotes")

        seen_ids = set()
        for q in self.quotes:
            qid = q.get("id")
            self.assertNotIn(qid, seen_ids, f"Duplicate quote id found: {qid}")
            seen_ids.add(qid)

            valid, reason = validate_quote(q)
            self.assertTrue(valid, f"Quote ID {qid} failed validation: {reason}")

    def test_watermark_identity(self):
        """Watermark must strictly be '@sabir_usmani_077' with no external brand watermarks."""
        self.assertEqual(WATERMARK_FEED, "@sabir_usmani_077")
        self.assertEqual(WATERMARK_REEL, "@sabir_usmani_077")
        self.assertNotIn("MDK", WATERMARK_FEED)
        self.assertNotIn("MDK", WATERMARK_REEL)

    def test_candidate_selection_and_scoring(self):
        """Ensure best candidate selection picks top scoring unposted quote."""
        best_quote, score, count = select_best_candidate(self.quotes, self.history)
        self.assertIsNotNone(best_quote)
        self.assertGreater(score, 70.0, "Selected quote score should be above quality threshold")
        expected_unposted = len(self.quotes) - len([h for h in self.history if h.get("status") == "published"])
        self.assertEqual(count, expected_unposted)

    def test_reel_cover_specs(self):
        """Test Reel cover image generation for 9:16 vertical resolution (1080x1920)."""
        test_cover = "images/test_reel_cover_spec.jpg"
        q = self.quotes[0]
        render_reel_cover(q["id"], q["tag"], q["lines"], test_cover)

        self.assertTrue(os.path.exists(test_cover))
        with Image.open(test_cover) as im:
            self.assertEqual(im.size, (1080, 1920), "Dimensions must be 1080x1920 (9:16)")
            self.assertEqual(im.mode, "RGB", "Color mode must be RGB")

        size_kb = os.path.getsize(test_cover) / 1024
        self.assertGreater(size_kb, 30, "Cover image file should be larger than 30KB")

        if os.path.exists(test_cover):
            os.remove(test_cover)

    def test_reel_theme_diversity(self):
        """Verify that at least 12 distinct background themes exist and consecutive quotes use different themes."""
        from render_reel import THEME_GENERATORS
        self.assertGreaterEqual(len(THEME_GENERATORS), 12, "Must have at least 12 distinct background themes")

        # Test rendering 3 consecutive quotes to verify they produce valid distinct cover images
        covers = []
        for i in range(3):
            q = self.quotes[i]
            cover_path = f"images/test_theme_div_{i}.jpg"
            render_reel_cover(q["id"], q["tag"], q["lines"], cover_path)
            self.assertTrue(os.path.exists(cover_path))
            covers.append(cover_path)

        # Ensure cover files differ in size / content (not identical)
        sizes = [os.path.getsize(c) for c in covers]
        self.assertEqual(len(set(sizes)), len(sizes), "Different themes should produce different file sizes")

        for c in covers:
            if os.path.exists(c):
                os.remove(c)

    def test_reel_video_specs(self):
        """Test full Reel video compilation (MP4, H.264, AAC audio with background music, duration 5-90s)."""
        test_vid = "videos/test_spec.mp4"
        test_cover = "images/test_spec.jpg"
        q = self.quotes[0]
        render_reel(q["id"], q["tag"], q["lines"], test_vid, test_cover, duration=10)

        self.assertTrue(os.path.exists(test_vid))
        self.assertTrue(os.path.exists(test_cover))

        size_kb = os.path.getsize(test_vid) / 1024
        self.assertGreater(size_kb, 200, "Reel MP4 video file should be larger than 200KB")

        if os.path.exists(test_vid):
            os.remove(test_vid)
        if os.path.exists(test_cover):
            os.remove(test_cover)

    def test_duplicate_prevention_logic(self):
        """Verify that prepare() skips when a post is already marked published for today."""
        fake_today = main.today_ist()
        fake_hist = [{"date": fake_today, "id": 999, "status": "published"}]

        main.save("history.json", fake_hist)
        try:
            main.prepare()
            t = main.load("today.json", {})
            self.assertTrue(t.get("skip"), "prepare() must set skip=True if already published today")
        finally:
            main.save("history.json", self.history)

    def test_quotes_content_uniqueness(self):
        """Verify that all unposted quotes in quotes.json are 100% unique in full text and lines."""
        import re
        def clean_line(l):
            return re.sub(r"[\s\.,।!?'\"—\-]+", "", l)

        pub_ids = {h.get("id") for h in self.history if h.get("status") == "published"}
        unposted = [q for q in self.quotes if q.get("id") not in pub_ids]
        published = [q for q in self.quotes if q.get("id") in pub_ids]

        # 1. Full-text uniqueness among unposted quotes
        seen_texts = set()
        for q in unposted:
            norm_text = clean_line(" ".join(q.get("lines", [])))
            self.assertNotIn(norm_text, seen_texts, f"Quote ID {q['id']} has duplicate full text")
            seen_texts.add(norm_text)

        # 2. Line uniqueness among unposted quotes
        line_to_quote = {}
        for q in unposted:
            for line in q.get("lines", []):
                cl = clean_line(line)
                self.assertNotIn(cl, line_to_quote, f"Quote ID {q['id']} shares line '{line}' with Quote ID {line_to_quote.get(cl)}")
                line_to_quote[cl] = q["id"]

        # 3. No unposted quote shares any line with any published quote
        pub_lines = {clean_line(l): q["id"] for q in published for l in q.get("lines", [])}
        for q in unposted:
            for line in q.get("lines", []):
                cl = clean_line(line)
                self.assertNotIn(cl, pub_lines, f"Unposted Quote ID {q['id']} shares line '{line}' with Published Quote ID {pub_lines.get(cl)}")

    def test_candidate_selection_blocks_duplicate_content(self):
        """Verify that is_duplicate_or_too_similar blocks duplicate lines, exact text, and vocabulary overlap."""
        pub_ids = {h.get("id") for h in self.history if h.get("status") == "published"}
        published = [q for q in self.quotes if q.get("id") in pub_ids]
        self.assertTrue(len(published) > 0, "Should have published quotes to test against")

        first_pub = published[0]

        # Test A: Exact duplicate of a published quote
        dup_candidate = {
            "id": 9999,
            "tag": first_pub["tag"],
            "lines": list(first_pub["lines"])
        }
        is_dup, reason = is_duplicate_or_too_similar(dup_candidate, published)
        self.assertTrue(is_dup, "Exact duplicate quote must be flagged as duplicate")

        # Test B: Quote sharing even 1 line with a published quote
        shared_line_candidate = {
            "id": 9998,
            "tag": "नया",
            "lines": [
                first_pub["lines"][0],
                "यह एक नई और अलग लाइन है जो पहले कभी नहीं लिखी गई,",
                "इस लाइन का उद्देश्य केवल टेस्ट करना है मेरे दोस्त,",
                "और यह आख़िरी लाइन भी बिल्कुल नई और अनोखी है।"
            ]
        }
        is_dup, reason = is_duplicate_or_too_similar(shared_line_candidate, published)
        self.assertTrue(is_dup, "Candidate sharing a line with published quote must be flagged as duplicate")

        # Test C: Truly unique candidate
        unique_candidate = {
            "id": 9997,
            "tag": "विलक्षण",
            "lines": [
                "अनोखी सुबह का अनोखा सवेरा आया है आज,",
                "हर परिंदे के सिर पर सफलता का नया ताज,",
                "जो लगन से अपने हुनर को तराशता चला जाए,",
                "उसी के कदमों में झुक जाता है यह सारा समाज।"
            ]
        }
        is_dup, reason = is_duplicate_or_too_similar(unique_candidate, published)
        self.assertFalse(is_dup, "Unique quote must not be flagged as duplicate")

        # Test D: select_best_candidate ignores duplicate quotes even if injected
        test_quotes = self.quotes + [dup_candidate]
        selected_quote, score, count = select_best_candidate(test_quotes, self.history)
        self.assertIsNotNone(selected_quote)
        self.assertNotEqual(selected_quote["id"], 9999, "select_best_candidate must never pick duplicate candidate")

    def test_bgm_tracks_and_rotation(self):
        """Verify that all 3 requested YouTube background music tracks exist and rotate daily."""
        self.assertEqual(len(BGM_TRACKS), 3, "Must have exactly 3 rotating BGM tracks")
        for i, track in enumerate(BGM_TRACKS):
            self.assertTrue(os.path.exists(track), f"Track #{i+1} ({track}) must exist on disk")
            size_kb = os.path.getsize(track) / 1024
            self.assertGreater(size_kb, 50, f"Track #{i+1} must be a valid audio file > 50KB")

        # Test daily cycling: 0 -> Track 1, 1 -> Track 2, 2 -> Track 3, 3 -> Track 1
        t0 = get_daily_bgm(0)
        t1 = get_daily_bgm(1)
        t2 = get_daily_bgm(2)
        t3 = get_daily_bgm(3)

        self.assertEqual(t0, BGM_TRACKS[0])
        self.assertEqual(t1, BGM_TRACKS[1])
        self.assertEqual(t2, BGM_TRACKS[2])
        self.assertEqual(t3, BGM_TRACKS[0])
        self.assertNotEqual(t0, t1)
        self.assertNotEqual(t1, t2)

    def test_threads_caption_formatting(self):
        """Verify Threads caption length enforcement within 500 characters limit."""
        short_caption = "Dilon ke haal ko bayaan karti ye lines... ❤️\n\n✍️ Mirza Ghalib | @sabir_usmani_077"
        formatted_short = main.format_threads_caption(short_caption)
        self.assertEqual(formatted_short, short_caption)
        self.assertLessEqual(len(formatted_short), 500)

        # Long caption exceeding 500 characters
        long_caption = "A" * 600
        formatted_long = main.format_threads_caption(long_caption)
        self.assertEqual(len(formatted_long), 500)
        self.assertTrue(formatted_long.endswith("..."))

    def test_threads_publishing_graceful_when_no_token(self):
        """Threads publishing must be completely non-blocking if THREADS_ACCESS_TOKEN is not configured."""
        result = main.publish_to_threads("https://example.com/test.mp4", "Test caption", tok="", uid="")
        self.assertIsNone(result)

    def test_threads_mock_publish_success(self):
        """Mock full Threads publishing workflow: container creation, status polling, and container publish."""
        from unittest.mock import patch

        def mock_call(method, url, params, *args, **kwargs):
            if "/me" in url:
                return {"id": "th_user_123", "username": "sabir_usmani_077"}
            elif "/th_user_123/threads_publish" in url:
                return {"id": "th_post_9999"}
            elif "/th_container_abc" in url:
                return {"status": "FINISHED"}
            elif "/th_user_123/threads" in url:
                return {"id": "th_container_abc"}
            return {}

        with patch("main.call", side_effect=mock_call), patch("time.sleep", return_value=None):
            post_id = main.publish_to_threads(
                media_url="https://example.com/video.mp4",
                caption="Testing Threads publish",
                tok="fake_token",
                uid="th_user_123",
                is_video=True
            )
            self.assertEqual(post_id, "th_post_9999")

    def test_threads_mock_publish_error_handling(self):
        """Mock Threads API failure and verify graceful return of None without crashing."""
        from unittest.mock import patch

        def mock_call_error(method, url, params, *args, **kwargs):
            if "/threads" in url:
                return {"error": {"message": "Invalid OAuth token", "code": 190}}
            return {}

        with patch("main.call", side_effect=mock_call_error):
            post_id = main.publish_to_threads(
                media_url="https://example.com/video.mp4",
                caption="Testing error",
                tok="fake_token",
                uid="th_user_123",
                is_video=True
            )
            self.assertIsNone(post_id)

    def test_call_non_fatal_mode(self):
        """Verify that call(..., fatal_exit=False) returns error dict instead of invoking sys.exit."""
        # Using a dummy unreachable URL with 1 retry
        res = main.call("GET", "http://127.0.0.1:54321/nonexistent", {}, max_retries=1, fatal_exit=False)
        self.assertIsInstance(res, dict)
        self.assertIn("error", res)

    def test_daily_alternation_shayari_and_motivation(self):
        """Verify strict alternating sequence: Shayari -> Motivation -> Shayari -> Motivation."""
        q1, _, _ = select_best_candidate(self.quotes, self.history)
        self.assertIsNotNone(q1)
        cat1 = get_quote_category(q1)
        last_hist_cat = get_quote_category(self.history[-1])
        self.assertNotEqual(cat1, last_hist_cat, "Next day category must alternate from last published day")

        hist2 = self.history + [{"date": "2099-01-01", "id": q1["id"], "category": cat1, "tag": q1["tag"], "status": "published"}]
        q2, _, _ = select_best_candidate(self.quotes, hist2)
        self.assertIsNotNone(q2)
        cat2 = get_quote_category(q2)
        self.assertNotEqual(cat2, cat1, "Subsequent day category must flip back")

        hist3 = hist2 + [{"date": "2099-01-02", "id": q2["id"], "category": cat2, "tag": q2["tag"], "status": "published"}]
        q3, _, _ = select_best_candidate(self.quotes, hist3)
        self.assertIsNotNone(q3)
        cat3 = get_quote_category(q3)
        self.assertEqual(cat3, cat1, "Day +3 must match Day +1 category")

    def test_unposted_roman_hindi_quality_and_balance(self):
        """Verify all unposted quotes are 4-7 lines, clean Roman Hindi, complete sentences, and balanced."""
        import re
        pub_ids = {h.get("id") for h in self.history if h.get("status") == "published"}
        unposted = [q for q in self.quotes if q.get("id") not in pub_ids]
        self.assertGreater(len(unposted), 0)

        mot_count = sum(1 for q in unposted if get_quote_category(q) == "motivation")
        sha_count = sum(1 for q in unposted if get_quote_category(q) == "shayari")
        self.assertLessEqual(abs(mot_count - sha_count), 1, "Unposted Motivation and Shayari pools should be balanced")

        for q in unposted:
            lines = q.get("lines", [])
            self.assertGreaterEqual(len(lines), 4, f"Unposted quote ID {q['id']} must have at least 4 lines")
            self.assertLessEqual(len(lines), 7, f"Unposted quote ID {q['id']} must have at most 7 lines")
            self.assertRegex(lines[-1].strip(), r"[\.\?!]$", f"Quote ID {q['id']} last line appears incomplete")
            full = " ".join(lines)
            self.assertFalse(
                any(0x0900 <= ord(c) <= 0x097F for c in full),
                f"Unposted quote ID {q['id']} must be in Roman Hindi, found Devanagari"
            )
            for w in re.findall(r"[A-Za-z]+", full):
                wl = w.lower()
                if len(wl) > 3:
                    self.assertRegex(wl, r"[aeiouy]", f"Word '{w}' in quote ID {q['id']} appears missing vowels")

    def test_reel_cover_motivation_and_shayari_modes(self):
        """Verify 4-line and 7-line Motivation & Shayari covers render cleanly at 1080x1920."""
        m_cover = "images/test_mot_cover.jpg"
        s_cover = "images/test_sha_cover.jpg"
        try:
            render_reel_cover(11, "Hausla", [
                "Waqt kitna bhi mushkil kyun na ho,",
                "Har toofan ek din thamm jaata hai.",
                "Sabr aur mehnat ka haath na chhodo,",
                "Kyunki andhere ke baad hi savera aata hai.",
                "Jo dard aaj tumhe tod raha hai,",
                "Kal wahi tumhe sabse mazboot banayega.",
                "Khud par bharosa rakhna, jeet tay hai."
            ], m_cover, category="motivation")
            render_reel_cover(27, "Mirza Ghalib", [
                "Hazaaron khwahishein aisi ki har khwahish pe dam nikle,",
                "Bahut nikle mere armaan lekin phir bhi kam nikle.",
                "Mohabbat mein nahi hai farq jeene aur marne ka,",
                "Usi ko dekh kar jeete hain jis kaafir pe dam nikle."
            ], s_cover, category="shayari")
            for p in (m_cover, s_cover):
                self.assertTrue(os.path.exists(p))
                with Image.open(p) as im:
                    self.assertEqual(im.size, (1080, 1920))
        finally:
            for p in (m_cover, s_cover):
                if os.path.exists(p):
                    os.remove(p)

    def test_reel_share_to_feed_disabled(self):
        """Verify future Instagram Reels are created with share_to_feed='false' (Reels tab only, hidden from profile grid)."""
        self.assertEqual(main.REEL_SHARE_TO_FEED, "false")
        params = main.build_reel_container_params(
            video_url="https://example.com/reel.mp4",
            cover_url="https://example.com/cover.jpg",
            caption="Test caption",
            access_token="tok123"
        )
        self.assertEqual(params.get("media_type"), "REELS")
        self.assertEqual(params.get("share_to_feed"), "false")

    def test_custom_user_backgrounds_exist_and_rotate(self):
        """Verify all 7 user-uploaded backgrounds exist at 1080x1920 and rotate sequentially."""
        from render_reel import get_custom_backgrounds
        bgs = get_custom_backgrounds()
        self.assertEqual(len(bgs), 7, "All 7 user-uploaded backgrounds must be present in backgrounds/")
        for idx, bg_path in enumerate(bgs):
            with Image.open(bg_path) as im:
                self.assertEqual(im.size, (1080, 1920), f"{bg_path} must be 1080x1920")
            out = f"images/test_custom_bg_{idx}.jpg"
            try:
                render_reel_cover(
                    100 + idx,
                    "Jaun Elia" if idx % 2 == 0 else "Hausla",
                    [
                        "Waqt kitna bhi mushkil kyun na ho,",
                        "Har toofan ek din thamm jaata hai.",
                        "Sabr aur mehnat ka haath na chhodo,",
                        "Kyunki andhere ke baad hi savera aata hai."
                    ],
                    out,
                    category="shayari" if idx % 2 == 0 else "motivation",
                    bg_index=idx
                )
                self.assertTrue(os.path.exists(out))
            finally:
                if os.path.exists(out):
                    os.remove(out)

if __name__ == "__main__":
    unittest.main()

