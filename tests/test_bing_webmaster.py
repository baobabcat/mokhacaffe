import importlib.util
import io
import unittest
import urllib.error
from contextlib import redirect_stdout
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "bing_webmaster", ROOT / "tools" / "bing_webmaster.py"
)
assert SPEC is not None
bing_webmaster = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(bing_webmaster)


class BingWebmasterOutputTests(unittest.TestCase):
    def test_crawl_stats_prints_bing_dates_as_utc_iso_dates(self):
        payload = {
            "d": [
                {
                    "Date": "/Date(1788220800000)/",
                    "CrawledPages": 4,
                }
            ]
        }

        with patch.object(bing_webmaster, "call", return_value=payload):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster._stats("GetCrawlStats")

        self.assertIn('"Date": "2026-09-01T00:00:00Z"', output.getvalue())
        self.assertNotIn("/Date(", output.getvalue())

    def test_crawl_stats_summarizes_full_window_and_latest_snapshot(self):
        rows = [
            {
                "Date": "/Date(1788220800000)/",
                "CrawledPages": 4,
                "CrawlErrors": 1,
                "InIndex": 2,
            },
            {
                "Date": "/Date(1790899200000)/",
                "CrawledPages": 3,
                "CrawlErrors": 0,
                "InIndex": 5,
            },
        ]

        with patch.object(bing_webmaster, "call", return_value={"d": rows}):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster._stats("GetCrawlStats")

        self.assertIn(
            "summary: 2 rows, 7 crawled pages, 1 crawl error, "
            "2026-09-01T00:00:00Z to 2026-10-02T00:00:00Z; "
            "latest: 3 crawled pages, 0 crawl errors, 5 in index",
            output.getvalue(),
        )

    def test_crawl_stats_prints_newest_rows_first(self):
        rows = [
            {
                "Date": "/Date(1788220800000)/",
                "CrawledPages": 4,
                "CrawlErrors": 1,
                "InIndex": 2,
            },
            {
                "Date": "/Date(1790899200000)/",
                "CrawledPages": 3,
                "CrawlErrors": 0,
                "InIndex": 5,
            },
        ]

        with patch.object(bing_webmaster, "call", return_value={"d": rows}):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster._stats("GetCrawlStats")

        report = output.getvalue()
        self.assertLess(
            report.index('"Date": "2026-10-02T00:00:00Z"'),
            report.index('"Date": "2026-09-01T00:00:00Z"'),
        )

    def test_query_stats_prints_totals_across_every_returned_row(self):
        rows = [
            {
                "Date": "/Date(1788134400000)/",
                "Clicks": 1,
                "Impressions": 4,
                "Query": "moka pot",
            },
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 3,
                "Query": "mokha coffee",
            },
        ] + [
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 1,
                "Query": f"query {number}",
            }
            for number in range(19)
        ]

        with patch.object(bing_webmaster, "call", return_value={"d": rows}):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster._stats("GetQueryStats")

        report = output.getvalue()
        self.assertIn(
            "summary: 21 rows, 26 impressions, 1 click, "
            "2026-08-31T00:00:00Z to 2026-09-01T00:00:00Z",
            report,
        )
        self.assertIn("... 1 more", report)

    def test_query_stats_summary_weights_position_by_impressions(self):
        rows = [
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 4,
                "AvgImpressionPosition": 2,
                "Query": "moka pot",
            },
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 1,
                "AvgImpressionPosition": 8,
                "Query": "mokha coffee",
            },
        ]

        with patch.object(bing_webmaster, "call", return_value={"d": rows}):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster._stats("GetQueryStats")

        self.assertIn("impression-weighted position 3.2", output.getvalue())

    def test_search_summary_reconciles_aggregate_and_visible_impressions(self):
        aggregate_rows = [
            {"Date": "/Date(1788220800000)/", "Clicks": 0, "Impressions": 5},
            {"Date": "/Date(1788393600000)/", "Clicks": 0, "Impressions": 1},
        ]
        query_rows = [
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 5,
                "AvgImpressionPosition": 4.6,
                "Query": "moka pot",
            }
        ]
        page_rows = [
            {
                "Date": "/Date(1788220800000)/",
                "Clicks": 0,
                "Impressions": 5,
                "AvgImpressionPosition": 4.6,
                "Query": "https://mokhacaffe.com/journal/moka-pot-properly/",
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": query_rows},
            "GetPageStats": {"d": page_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn("aggregate: 6 impressions, 0 clicks", report)
        self.assertIn(
            "aggregate window: 2026-09-01T00:00:00Z to 2026-09-03T00:00:00Z",
            report,
        )
        self.assertIn(
            "visible query window: 2026-09-01T00:00:00Z to 2026-09-01T00:00:00Z",
            report,
        )
        self.assertIn(
            "visible page window: 2026-09-01T00:00:00Z to 2026-09-01T00:00:00Z",
            report,
        )
        self.assertIn("visible queries: 5 impressions (83.3% of aggregate)", report)
        self.assertIn("visible pages: 5 impressions (83.3% of aggregate)", report)
        self.assertIn("omitted from query details: 1 impression", report)
        self.assertIn("omitted from page details: 1 impression", report)
        self.assertIn("visible query lag: 2 days behind aggregate", report)
        self.assertIn("visible page lag: 2 days behind aggregate", report)
        self.assertIn("visible impression-weighted position: 4.6", report)

    def test_search_summary_reports_clicks_omitted_from_detail_reports(self):
        aggregate_rows = [
            {"Date": "/Date(1788393600000)/", "Clicks": 1, "Impressions": 4},
        ]
        query_rows = [
            {
                "Date": "/Date(1788307200000)/",
                "Clicks": 0,
                "Impressions": 1,
                "AvgImpressionPosition": 4,
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": query_rows},
            "GetPageStats": {"d": query_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn("omitted from query details: 3 impressions, 1 click", report)
        self.assertIn("omitted from page details: 3 impressions, 1 click", report)

    def test_search_summary_names_clicked_query_and_page_rows(self):
        aggregate_rows = [
            {"Date": "/Date(1791504000000)/", "Clicks": 1, "Impressions": 3},
        ]
        query_rows = [
            {
                "Date": "/Date(1791504000000)/",
                "Clicks": 1,
                "Impressions": 1,
                "AvgImpressionPosition": 1,
                "Query": "chart for multi size coffee brewer",
            }
        ]
        page_rows = [
            {
                "Date": "/Date(1791504000000)/",
                "Clicks": 1,
                "Impressions": 3,
                "AvgImpressionPosition": 4,
                "Query": "https://mokhacaffe.com/coffee-grind-size-chart/",
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": query_rows},
            "GetPageStats": {"d": page_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn(
            "clicked query: 1 click, 1 impression, 2026-10-09T00:00:00Z, "
            "chart for multi size coffee brewer",
            report,
        )
        self.assertIn(
            "clicked page: 1 click, 3 impressions, 2026-10-09T00:00:00Z, "
            "https://mokhacaffe.com/coffee-grind-size-chart/",
            report,
        )

    def test_search_summary_separates_delayed_window_from_overlapping_omissions(self):
        aggregate_rows = [
            {"Date": "/Date(1790899200000)/", "Clicks": 0, "Impressions": 7},
            {"Date": "/Date(1790985600000)/", "Clicks": 1, "Impressions": 4},
        ]
        detail_rows = [
            {
                "Date": "/Date(1790899200000)/",
                "Clicks": 0,
                "Impressions": 6,
                "AvgImpressionPosition": 4.5,
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": detail_rows},
            "GetPageStats": {"d": detail_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn(
            "aggregate after visible query window: 4 impressions, 1 click", report
        )
        self.assertIn(
            "omitted within overlapping query window: 1 impression, 0 clicks", report
        )
        self.assertIn(
            "aggregate after visible page window: 4 impressions, 1 click", report
        )
        self.assertIn(
            "omitted within overlapping page window: 1 impression, 0 clicks", report
        )

    def test_search_summary_uses_singular_labels_for_one_click_and_one_day(self):
        aggregate_rows = [
            {"Date": "/Date(1790985600000)/", "Clicks": 1, "Impressions": 4},
        ]
        detail_rows = [
            {
                "Date": "/Date(1790899200000)/",
                "Clicks": 1,
                "Impressions": 3,
                "AvgImpressionPosition": 4.5,
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": detail_rows},
            "GetPageStats": {"d": detail_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn("aggregate: 4 impressions, 1 click\n", report)
        self.assertIn("visible queries: 3 impressions (75.0% of aggregate), 1 click", report)
        self.assertIn("visible query lag: 1 day behind aggregate", report)
        self.assertNotIn("1 clicks", report)
        self.assertNotIn("1 days", report)

    def test_search_summary_reports_different_detail_lags(self):
        aggregate_rows = [
            {"Date": "/Date(1788393600000)/", "Clicks": 0, "Impressions": 7},
        ]
        query_rows = [
            {
                "Date": "/Date(1788393600000)/",
                "Clicks": 0,
                "Impressions": 6,
                "AvgImpressionPosition": 4.5,
            }
        ]
        page_rows = [
            {
                "Date": "/Date(1787788800000)/",
                "Clicks": 0,
                "Impressions": 5,
                "AvgImpressionPosition": 4.6,
            }
        ]
        payloads = {
            "GetRankAndTrafficStats": {"d": aggregate_rows},
            "GetQueryStats": {"d": query_rows},
            "GetPageStats": {"d": page_rows},
        }

        with patch.object(
            bing_webmaster, "call", side_effect=lambda method, _params: payloads[method]
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_search_summary(None)

        report = output.getvalue()
        self.assertIn("visible query lag: 0 days behind aggregate", report)
        self.assertIn("visible page lag: 7 days behind aggregate", report)

    def test_main_exposes_crawl_issues_report(self):
        rows = [
            {
                "Url": "https://mokhacaffe.com/missing",
                "IssueType": "Http404",
            }
        ]

        with (
            patch.object(bing_webmaster, "call", return_value={"d": rows}) as call,
            patch("sys.argv", ["bing_webmaster.py", "crawl-issues"]),
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.main()

        call.assert_called_once_with("GetCrawlIssues", {"siteUrl": bing_webmaster.SITE})
        self.assertIn('"IssueType": "Http404"', output.getvalue())

    def test_url_info_prints_missing_date_sentinel_as_an_iso_date(self):
        payload = {
            "d": {
                "DiscoveryDate": "/Date(-62135596800000)/",
                "LastCrawledDate": "/Date(-62135596800000)/",
                "HttpStatus": 0,
            }
        }

        with patch.object(bing_webmaster, "call", return_value=payload):
            output = io.StringIO()
            with redirect_stdout(output):
                bing_webmaster.cmd_urlinfo(SimpleNamespace(url="https://example.com/"))

        self.assertIn('"DiscoveryDate": "0001-01-01T00:00:00Z"', output.getvalue())
        self.assertIn('"LastCrawledDate": "0001-01-01T00:00:00Z"', output.getvalue())
        self.assertNotIn("/Date(", output.getvalue())

    def test_call_retries_bing_throttle_before_succeeding(self):
        throttle = urllib.error.HTTPError(
            "https://ssl.bing.com/example",
            400,
            "Bad Request",
            Message(),
            io.BytesIO(b'{"ErrorCode":5,"Message":"ERROR!!! ThrottleHost"}'),
        )
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"d":{"Url":"https://mokhacaffe.com/"}}'

        with (
            patch.dict("os.environ", {"BING_WEBMASTER_API_KEY": "test-key"}),
            patch.object(
                bing_webmaster.urllib.request,
                "urlopen",
                side_effect=[throttle, response],
            ) as urlopen,
            patch("time.sleep") as sleep,
        ):
            result = bing_webmaster.call(
                "GetUrlInfo",
                {"siteUrl": bing_webmaster.SITE, "url": bing_webmaster.SITE},
            )

        self.assertEqual(result["d"]["Url"], bing_webmaster.SITE)
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(2)
        self.assertTrue(throttle.fp.closed)

    def test_call_does_not_retry_non_400_with_throttle_marker(self):
        error = urllib.error.HTTPError(
            "https://ssl.bing.com/example",
            500,
            "Server Error",
            Message(),
            io.BytesIO(b'{"Message":"ThrottleHost"}'),
        )

        with (
            patch.dict("os.environ", {"BING_WEBMASTER_API_KEY": "test-key"}),
            patch.object(
                bing_webmaster.urllib.request,
                "urlopen",
                side_effect=error,
            ) as urlopen,
            patch("time.sleep") as sleep,
            self.assertRaises(SystemExit),
        ):
            bing_webmaster.call("GetUrlInfo")

        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_call_detects_throttle_beyond_display_excerpt_and_backs_off_twice(self):
        throttle_late = urllib.error.HTTPError(
            "https://ssl.bing.com/example",
            400,
            "Bad Request",
            Message(),
            io.BytesIO(b"x" * 350 + b"ThrottleHost"),
        )
        throttle_again = urllib.error.HTTPError(
            "https://ssl.bing.com/example",
            400,
            "Bad Request",
            Message(),
            io.BytesIO(b'{"Message":"ThrottleHost"}'),
        )
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"d":{}}'

        with (
            patch.dict("os.environ", {"BING_WEBMASTER_API_KEY": "test-key"}),
            patch.object(
                bing_webmaster.urllib.request,
                "urlopen",
                side_effect=[throttle_late, throttle_again, response],
            ) as urlopen,
            patch("time.sleep") as sleep,
        ):
            result = bing_webmaster.call("GetUrlInfo")

        self.assertEqual(result, {"d": {}})
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual([item.args[0] for item in sleep.call_args_list], [2, 4])

    def test_readable_dates_preserves_unrepresentable_microsoft_dates(self):
        values = [
            "/Date(999999999999999999999999)/",
            f"/Date({'9' * 5000})/",
        ]

        self.assertEqual(bing_webmaster.readable_dates(values), values)


if __name__ == "__main__":
    unittest.main()
