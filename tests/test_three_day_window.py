"""Verify exactly three Eastern dates and protected archive rollover."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import archive
import three_day_window as win


class MLBThreeDayWindowTests(unittest.TestCase):
    def test_before_three_am_retains_prior_reporting_day(self):
        before = datetime(2026, 11, 23, 7, 59, tzinfo=timezone.utc)
        self.assertEqual(
            [x.isoformat() for x in win.three_days(before)],
            ["2026-11-21", "2026-11-22", "2026-11-23"],
        )

    def test_three_am_rolls_forward_exactly_one_date(self):
        at = datetime(2026, 11, 23, 8, 0, tzinfo=timezone.utc)
        self.assertEqual(
            [x.isoformat() for x in win.three_days(at)],
            ["2026-11-22", "2026-11-23", "2026-11-24"],
        )

    def test_dst_start_keeps_three_am_local(self):
        before = datetime(2027, 3, 14, 6, 59, tzinfo=timezone.utc)
        after = datetime(2027, 3, 14, 7, 0, tzinfo=timezone.utc)
        self.assertEqual(win.reporting_day(before), date(2027, 3, 13))
        self.assertEqual(win.reporting_day(after), date(2027, 3, 14))

    def test_dst_end_keeps_three_am_local(self):
        before = datetime(2026, 11, 1, 7, 59, tzinfo=timezone.utc)
        after = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
        self.assertEqual(win.reporting_day(before), date(2026, 10, 31))
        self.assertEqual(win.reporting_day(after), date(2026, 11, 1))

    def test_year_and_month_boundary(self):
        now = datetime(2027, 1, 1, 14, tzinfo=timezone.utc)
        self.assertEqual(
            [d.isoformat() for d in win.three_days(now)],
            ["2026-12-31", "2027-01-01", "2027-01-02"],
        )

    def test_unusual_games_visible_even_in_offseason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calendar.json"
            days = [date(2027, 4, 19), date(2027, 4, 20), date(2027, 4, 21)]
            path.write_text(json.dumps({"game_days": ["2027-04-21"]}))
            self.assertTrue(win.scheduled_games_in_window(path, days))
            self.assertFalse(win.scheduled_games_in_window(
                path, [date(2027, 4, 22), date(2027, 4, 23), date(2027, 4, 24)]
            ))

    def test_naive_datetime_rejected(self):
        with self.assertRaises(ValueError):
            win.three_days(datetime(2026, 11, 23, 3))

    def test_archive_before_removing_oldest_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feed = root / "gamebooks.json"
            saved = root / "archive.json"
            old = {"id": "old", "date": "2026-11-21", "label": "Old game",
                   "pdf_url": "https://statsdmz.mlb.com/gameday/1/box-score"}
            keep = {"id": "keep", "date": "2026-11-22", "label": "Today"}
            feed.write_text(json.dumps({"games": [old, keep]}))
            saved.write_text(json.dumps({"games": [
                {"id": "previous", "date": "2026-11-20", "label": "Previous game",
                 "pdf_url": "https://statsdmz.mlb.com/gameday/2/box-score"}
            ]}))
            days = [date(2026, 11, 22), date(2026, 11, 23), date(2026, 11, 24)]
            self.assertEqual(
                win.archive_outgoing_games(feed, saved, days, archive), 1)
            archived = json.loads(saved.read_text())
            ids = {g["id"] for g in archived["games"]}
            self.assertEqual(ids, {"old", "previous"})
            self.assertEqual(
                next(g for g in archived["games"] if g["id"] == "old")["pdf_url"],
                old["pdf_url"])
            before_second = saved.read_text()
            self.assertEqual(
                win.archive_outgoing_games(feed, saved, days, archive), 1)
            self.assertEqual(saved.read_text(), before_second)

    def test_corrupt_archive_refuses_feed_pruning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feed, saved = root / "gamebooks.json", root / "archive.json"
            feed.write_text(json.dumps({"games": [
                {"id": "old", "date": "2026-11-21", "label": "Old game"}
            ]}))
            saved.write_text("{ invalid json")
            original = feed.read_text()
            days = [date(2026, 11, 22), date(2026, 11, 23), date(2026, 11, 24)]
            with self.assertRaises(archive.ArchiveIntegrityError):
                win.archive_outgoing_games(feed, saved, days, archive)
            self.assertEqual(feed.read_text(), original)


class ReferenceMetadataTests(unittest.TestCase):
    def test_metadata_is_separate_from_archive_eligibility(self):
        import monitor
        teams={"away":{"score":2},"home":{"score":3}}
        game={"gameDate":"2026-11-28T20:00:00Z","neutralSite":True,
              "venue":{"name":"Example Park"},"status":{"abstractGameState":"Final"},
              "linescore":{"innings":[{"away":{"runs":2},"home":{"runs":3}}]}}
        item={}
        monitor.retain_reference(item,game,teams,"Final")
        self.assertEqual((item["away_score"],item["home_score"]),(2,3))
        self.assertEqual(item["period_scores"],{"away":[2],"home":[3]})
        self.assertEqual(item["start_time"],game["gameDate"])
        self.assertTrue(item["neutral_site"])
        self.assertEqual(item["venue_name"],"Example Park")
        self.assertNotIn("link_verification",item)
        self.assertNotIn("box_url",item)
        self.assertNotIn("plays_url",item)
        mismatch={}
        monitor.retain_reference(mismatch,game,{"away":{"score":4},"home":{"score":3}},"Final")
        self.assertNotIn("period_scores",mismatch)
        pending={}
        monitor.retain_reference(pending,dict(game,status={"abstractGameState":"Live"}),teams,"In Progress")
        self.assertNotIn("away_score",pending)
        self.assertNotIn("period_scores",pending)
        unknown={}
        monitor.retain_reference(unknown,dict(game,startTimeTBD=True),teams,"Final")
        self.assertNotIn("start_time",unknown)

if __name__ == "__main__":
    unittest.main()
