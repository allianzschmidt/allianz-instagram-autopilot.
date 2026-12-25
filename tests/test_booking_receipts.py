"""Offline regression checks. No Buffer connection and no publishing."""
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import master_publish as publisher
import audit_visual_integrity as audit
from audit_editorial_calendar import has_ready_media, upcoming_gap

class BookingTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(buffer_post_id="post1", buffer_asset_ids=["image1"],
                        review_status="verified", review_authority="master_2026_11_28_operational",
                        rights="own", review_note="checked", reviewed_at="2026-12-25",
                        expected_assets=1, caption="", due_at="2026-12-28T19:15:00Z")
        self.post = dict(id="post1", assets=[dict(id="image1")], text="",
                         dueAt=self.row["due_at"], status="scheduled")

    def test_strict_receipt(self):
        receipts = {"post1": self.row}
        def valid(post, blocked=()):
            return publisher.recognized_post(post, receipts, {"post1": "legacy"}, blocked)
        self.assertTrue(valid(self.post))
        self.assertFalse(valid(self.post, {"post1"}))
        for change in (dict(id="unknown"), dict(text="changed"), dict(assets=[]),
                       dict(assets=[dict(id="changed")]), dict(dueAt="2026-12-28T20:15:00Z")):
            self.assertFalse(valid(dict(self.post, **change)))
        with self.assertRaises(RuntimeError):
            publisher.receipt_index({"slots": [self.row, self.row]})

    def test_missing_day_escalation(self):
        day = datetime(2026, 12, 30).date()
        self.assertTrue(upcoming_gap(day, datetime(2026, 12, 28, 7, 29, tzinfo=timezone.utc)))
        self.assertFalse(upcoming_gap(day, datetime(2026, 12, 28, 7, 30, tzinfo=timezone.utc)))
        self.assertFalse(upcoming_gap(day, datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)))

    def test_real_plan(self):
        plan = json.loads(publisher.READY.read_text(encoding="utf8"))
        receipts = publisher.receipt_index(plan)
        dates = [publisher.parse(r["due_at"]) for r in plan["slots"]]
        self.assertEqual(len(dates), len(set(dates)))
        manifest = publisher.load_manifest()
        for row in plan["slots"]:
            if row["due_at"][:10] in ("2026-12-28", "2026-12-29") and row["assets"]:
                self.assertTrue(has_ready_media(row, manifest))
        posts = [dict(id=pid, text=r.get("caption"), dueAt=r["due_at"], status="scheduled",
                      assets=[dict(id=a) for a in r["buffer_asset_ids"]])
                 for pid,r in receipts.items() if "2026-12-25" <= r["due_at"][:10] <= "2026-12-28"]
        with patch.object(audit, "get_channel", return_value=({"id":"org"},{"id":"channel"})), patch.object(audit, "posts_from_buffer", return_value=posts):
            audit.main()
            posts.append(self.post)
            with self.assertRaises(SystemExit):
                audit.main()
