"""The municipal PDF's host fallback.

The municipality moved the table from www3 to www5 around 2026-12-12 without
updating the link on its own page, and nothing announced it: www3 simply began
returning 504 while www5 kept being updated. These tests pin the behaviour that
makes such a move visible instead of silent, and keep a dead primary host from
costing a run its municipal data.
"""

from __future__ import annotations

import unittest
from unittest import mock

from tree_watch import config, net
from tree_watch.sources import haifa_pdf


class _Response:
    def __init__(self, content: bytes = b"%PDF-1.5 fake") -> None:
        self.content = content


class HostOrderTests(unittest.TestCase):
    def test_primary_is_www5_and_www3_is_kept_as_a_fallback(self) -> None:
        """www5 is what the municipality publishes since 2026-12-28; www3 is the
        address it published for years, kept in case the move is reversed."""
        self.assertIn("www5.haifa.muni.il", config.PDF_URL)
        self.assertTrue(config.PDF_URL_FALLBACKS, "fallbacks must not be empty")
        self.assertTrue(
            any("www3.haifa.muni.il" in url for url in config.PDF_URL_FALLBACKS),
            "the officially published www3 URL must stay as a fallback",
        )

    def test_every_candidate_points_into_the_same_trees_directory(self) -> None:
        """A fallback that fetched a *different* document would silently mix two
        tables together. The primary is the directory whose default document is
        the table; the fallbacks name that same file explicitly. Nothing here
        may point anywhere but /trees/."""
        for url in (config.PDF_URL, *config.PDF_URL_FALLBACKS):
            path = url.split("haifa.muni.il", 1)[1]
            self.assertTrue(
                path == "/trees/"
                or path.startswith("/trees/%D7%A8%D7%A9%D7%99%D7%9E%D7%AA"),
                f"unexpected path {path!r} in {url}",
            )


class DownloadTests(unittest.TestCase):
    def test_uses_the_primary_host_and_does_not_touch_the_fallback(self) -> None:
        with mock.patch.object(haifa_pdf.net, "get", return_value=_Response()) as get:
            content = haifa_pdf._download()
        self.assertEqual(content, b"%PDF-1.5 fake")
        self.assertEqual(get.call_count, 1)
        self.assertIn("www5", get.call_args[0][0])

    def test_falls_back_when_the_primary_host_is_down(self) -> None:
        """This is the 504 we actually saw, for eleven days."""
        calls: list[str] = []

        def fake_get(url: str, **_: object) -> _Response:
            calls.append(url)
            if "www5" in url:
                raise net.FetchError("GET ... returned 504")
            return _Response(b"%PDF-1.5 from the fallback")

        with mock.patch.object(haifa_pdf.net, "get", side_effect=fake_get):
            content = haifa_pdf._download()

        self.assertEqual(content, b"%PDF-1.5 from the fallback")
        # Every www5 candidate is tried before falling through to www3.
        self.assertTrue(all("www5" in url for url in calls[:-1]), calls)
        self.assertIn("www3", calls[-1])

    def test_a_fallback_hit_is_logged_as_a_warning(self) -> None:
        """Running on the fallback must never be quiet — it means the primary
        moved again, which is exactly what cost us eleven days last time."""

        def fake_get(url: str, **_: object) -> _Response:
            if "www5" in url:
                raise net.FetchError("504")
            return _Response()

        with mock.patch.object(haifa_pdf.net, "get", side_effect=fake_get):
            with self.assertLogs(haifa_pdf.log, level="WARNING") as logged:
                haifa_pdf._download()

        joined = "\n".join(logged.output)
        self.assertIn("www3.haifa.muni.il", joined)
        self.assertIn("fallback", joined)

    def test_all_hosts_down_raises_and_names_each_one(self) -> None:
        """The source must fail loudly rather than return an empty table, which
        would look like 'the municipality published nothing today'."""
        with mock.patch.object(
            haifa_pdf.net, "get", side_effect=net.FetchError("504")
        ):
            with self.assertRaises(net.FetchError) as caught:
                haifa_pdf._download()

        message = str(caught.exception)
        self.assertIn("every known host failed", message)
        for url in (config.PDF_URL, *config.PDF_URL_FALLBACKS):
            self.assertIn(url.split("//", 1)[1].split("/", 1)[0], message)

    def test_a_200_that_is_not_a_pdf_falls_through(self) -> None:
        """The primary is a directory URL. If its default document is ever
        unset the server answers 200 with a listing or an error page; accepting
        that would hand pdfplumber HTML and look like a parser bug."""
        calls: list[str] = []

        def fake_get(url: str, **_: object) -> _Response:
            calls.append(url)
            if url == config.PDF_URL:
                return _Response(b"<html><title>Index of /trees/</title>")
            return _Response()

        with mock.patch.object(haifa_pdf.net, "get", side_effect=fake_get):
            with self.assertLogs(haifa_pdf.log, level="WARNING") as logged:
                content = haifa_pdf._download()

        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(calls), 1, "should have tried the next candidate")
        self.assertIn("not a PDF", "\n".join(logged.output))

    def test_a_non_pdf_everywhere_raises_rather_than_parsing_html(self) -> None:
        with mock.patch.object(
            haifa_pdf.net, "get", return_value=_Response(b"<html>nope</html>")
        ):
            with self.assertRaises(net.FetchError) as caught:
                haifa_pdf._download()
        self.assertIn("not a PDF", str(caught.exception))

    def test_an_explicit_url_is_used_verbatim(self) -> None:
        """Tests and tools pass a URL or a local file; that must not silently
        fall back to a live municipal host."""
        with mock.patch.object(
            haifa_pdf.net, "get", side_effect=net.FetchError("nope")
        ) as get:
            with self.assertRaises(net.FetchError):
                haifa_pdf._download("https://example.invalid/x.pdf")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args[0][0], "https://example.invalid/x.pdf")


if __name__ == "__main__":
    unittest.main()
