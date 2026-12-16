"""A source outage must not erase that source's history from the dashboard.

docs/data/stats.json is rebuilt from scratch every day. Before this guard, the
first 504 from the municipality wiped its entire archive: between 13 and 15
December 2026 the dashboard went from 2,951 records to 653, and nothing in the
output said why.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests import ROOT

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import build_stats  # noqa: E402
from tree_watch.sources import haifa_pdf, yeela as yeela_source  # noqa: E402


PREVIOUS = {
    "generated": "2026-12-12",
    "sources": {
        "haifa_pdf": {"ok": True, "as_of": "2026-12-12"},
        "yeela": {"ok": True, "as_of": "2026-12-12"},
    },
    "counts": {"records": 4},
    "records": [
        {"id": "haifa_pdf:2301", "source": "haifa_pdf", "date": "2026-11-02", "fell": 3},
        {"id": "haifa_pdf:2302", "source": "haifa_pdf", "date": "2026-11-09", "fell": 5},
        {"id": "yeela:16001", "source": "yeela", "date": "2026-11-20", "fell": 2},
        {"id": "yeela:16002", "source": "yeela", "date": "2026-11-21", "fell": 1},
    ],
}


def fresh_yeela_record(index: int) -> dict:
    return {
        "id": f"yeela:17{index:03d}",
        "source": "yeela",
        "date": "2026-12-16",
        "fell": 1,
    }


class CarryForwardHarness(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="treewatch-carry-"))
        self.out = self.dir / "stats.json"
        self.out.write_text(json.dumps(PREVIOUS, ensure_ascii=False), encoding="utf-8")

        self._pdf = build_stats.load_pdf_pages_live
        self._yeela = build_stats.load_yeela_rows_live
        self._to_record = build_stats.to_record
        self._geo = build_stats.GeoIndex
        self._resolver = build_stats.make_resolver

        # The geo index is irrelevant here and slow to load.
        build_stats.GeoIndex = lambda *a, **k: None
        build_stats.make_resolver = lambda geo: (lambda licence: None)

    def tearDown(self):
        build_stats.load_pdf_pages_live = self._pdf
        build_stats.load_yeela_rows_live = self._yeela
        build_stats.to_record = self._to_record
        build_stats.GeoIndex = self._geo
        build_stats.make_resolver = self._resolver
        shutil.rmtree(self.dir, ignore_errors=True)

    def args(self, **kw):
        base = dict(
            out=str(self.out), template="docs/index.html", self_contained=None,
            from_fixtures=False, skip_pdf=False, skip_yeela=False,
            skip_carry_forward=False, min_year=2020, log_level="ERROR",
        )
        base.update(kw)
        return argparse.Namespace(**base)

    def make_sources(self, *, pdf_ok: bool, yeela_ok: bool, fresh: int = 3):
        """Stub both loaders; a failing one raises as the real one would."""
        def pdf():
            if not pdf_ok:
                raise RuntimeError("504 Server Error: Gateway Timeout")
            return ["page"]

        def yeela():
            if not yeela_ok:
                raise RuntimeError("connection refused")
            return list(range(fresh))

        build_stats.load_pdf_pages_live = pdf
        build_stats.load_yeela_rows_live = yeela
        haifa_pdf_parse = lambda pages: ["m1", "m2"]  # noqa: E731
        yeela_parse = lambda rows: list(rows)  # noqa: E731
        self._patch(haifa_pdf, "parse_tables", haifa_pdf_parse)
        self._patch(yeela_source, "parse_rows", yeela_parse)

        counter = {"n": 0}

        def to_record(licence, match, kind):
            if kind == "requested":
                return {"id": f"haifa_pdf:9{licence}", "source": "haifa_pdf",
                        "date": "2026-12-16", "fell": 1}
            counter["n"] += 1
            return fresh_yeela_record(counter["n"])

        build_stats.to_record = to_record

    def _patch(self, module, name, value):
        original = getattr(module, name)
        setattr(module, name, value)
        self.addCleanup(setattr, module, name, original)


class TestMunicipalOutage(CarryForwardHarness):
    """The outage that actually happened."""

    def test_municipal_records_are_carried_forward(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        by_source = data["counts"]["by_source"]
        self.assertEqual(2, by_source["haifa_pdf"], "the archive must survive a 504")
        self.assertEqual(3, by_source["yeela"], "the working source is still fresh")

    def test_the_carried_records_are_the_previous_ones(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        ids = {r["id"] for r in data["records"] if r["source"] == "haifa_pdf"}
        self.assertEqual({"haifa_pdf:2301", "haifa_pdf:2302"}, ids)

    def test_the_output_says_the_source_is_stale_and_how_old(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        self.assertFalse(data["sources"]["haifa_pdf"]["ok"])
        self.assertEqual("2026-12-12", data["sources"]["haifa_pdf"]["as_of"])
        self.assertEqual(2, data["sources"]["haifa_pdf"]["carried"])

    def test_the_working_source_is_marked_current(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        self.assertTrue(data["sources"]["yeela"]["ok"])
        self.assertEqual(data["generated"], data["sources"]["yeela"]["as_of"])

    def test_the_failure_is_still_reported_in_problems(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        self.assertTrue(any("municipal" in p for p in data["problems"]))


class TestYeelaOutage(CarryForwardHarness):
    """The same protection in the other direction."""

    def test_yeela_records_are_carried_forward(self):
        self.make_sources(pdf_ok=True, yeela_ok=False)
        data = build_stats.build_dataset(self.args())
        by_source = data["counts"]["by_source"]
        self.assertEqual(2, by_source["yeela"])
        self.assertEqual(2, by_source["haifa_pdf"])
        self.assertFalse(data["sources"]["yeela"]["ok"])


class TestNormalRun(CarryForwardHarness):
    def test_nothing_is_carried_when_both_sources_work(self):
        self.make_sources(pdf_ok=True, yeela_ok=True)
        data = build_stats.build_dataset(self.args())
        for name in ("haifa_pdf", "yeela"):
            self.assertTrue(data["sources"][name]["ok"])
            self.assertNotIn("carried", data["sources"][name])
        self.assertEqual([], data["problems"])
        # Fresh records only — no duplicates from the previous file.
        ids = [r["id"] for r in data["records"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn("haifa_pdf:2301", ids)


class TestOptOut(CarryForwardHarness):
    def test_skip_carry_forward_restores_the_old_lossy_behaviour(self):
        self.make_sources(pdf_ok=False, yeela_ok=True)
        data = build_stats.build_dataset(self.args(skip_carry_forward=True))
        self.assertNotIn("haifa_pdf", data["counts"]["by_source"])
        self.assertEqual(0, data["sources"]["haifa_pdf"]["carried"])


class TestBothDown(CarryForwardHarness):
    def test_both_failing_aborts_without_writing(self):
        self.make_sources(pdf_ok=False, yeela_ok=False)
        before = self.out.read_bytes()
        with self.assertRaises(SystemExit):
            build_stats.build_dataset(self.args())
        self.assertEqual(before, self.out.read_bytes(),
                         "an aborted build must leave the last good file alone")


if __name__ == "__main__":
    unittest.main()
