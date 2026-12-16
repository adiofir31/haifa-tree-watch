"""The licence/request number printed so a reader can find it at the source."""

from __future__ import annotations

import unittest
from datetime import date

from tree_watch.main import (
    build_main_message,
    build_pending_message,
    format_licence_line,
)
from tree_watch.models import Licence, Source, Stage


def yeela(**kwargs):
    base = dict(
        source=Source.YEELA,
        source_id="16191",
        licence_id="1008109",
        street="הולנד",
        house="36",
        fell_count=3,
        species={"אורן": 3},
        appeal_last=date(2026, 11, 5),
    )
    base.update(kwargs)
    return Licence(**base)


def municipal(**kwargs):
    base = dict(
        source=Source.HAIFA_PDF,
        source_id="2310",
        street="שד' בת גלים",
        house="2",
        fell_count=1,
        species={"תמר מצוי- דקל": 1},
        appeal_last=date(2026, 11, 5),
    )
    base.update(kwargs)
    return Licence(**base)


class TestReference(unittest.TestCase):
    def test_yeela_reports_its_licence_number(self):
        self.assertEqual(("רישיון", "1008109"), yeela().reference)

    def test_municipal_reports_a_request_number_not_a_licence(self):
        label, value = municipal().reference
        self.assertEqual("בקשה", label)
        self.assertEqual("2310", value)

    def test_the_municipal_label_is_not_misleading(self):
        # The municipality publishes a request number, not a licence number.
        # Labelling it רישיון would mislead someone filing an objection.
        self.assertNotEqual("רישיון", municipal().reference[0])

    def test_a_pending_yeela_request_falls_back_to_its_request_id(self):
        record = yeela(licence_id=None, stage=Stage.PENDING)
        self.assertEqual(("בקשה", "16191"), record.reference)

    def test_the_number_is_tap_to_copy(self):
        # <code> renders as a tap-to-copy block in Telegram, which is the whole
        # point: the reader copies it straight into the source system.
        self.assertIn("<code>1008109</code>", yeela().reference_text)

    def test_no_reference_when_there_is_no_identifier(self):
        self.assertEqual("", Licence(source=Source.YEELA, source_id="").reference_text)


class TestInMessages(unittest.TestCase):
    def test_the_main_line_carries_the_number(self):
        line = format_licence_line(yeela())
        self.assertIn("רישיון: <code>1008109</code>", line)

    def test_it_comes_after_the_source(self):
        line = format_licence_line(yeela())
        self.assertLess(
            line.index("מקור:"), line.index("רישיון:"),
            "the source and its number only mean anything together",
        )

    def test_both_sources_appear_correctly_in_one_message(self):
        text = build_main_message([yeela(), municipal()], date(2026, 10, 26))
        self.assertIn("רישיון: <code>1008109</code>", text)
        self.assertIn("בקשה: <code>2310</code>", text)

    def test_pending_requests_carry_their_request_number(self):
        record = yeela(
            licence_id=None, stage=Stage.PENDING, species={}, appeal_last=None,
            block="11539", parcel="2038", applicant="יפה נוף",
        )
        text = build_pending_message([record], date(2026, 10, 26))
        self.assertIn("בקשה: <code>16191</code>", text)

    def test_nothing_else_on_the_line_was_disturbed(self):
        line = format_licence_line(municipal())
        for expected in ("שד' בת גלים 2", "עץ אחד", "תמר מצוי- דקל", "05/11/2026"):
            self.assertIn(expected, line)


if __name__ == "__main__":
    unittest.main()
