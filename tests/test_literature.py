import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from oamd import literature

ARXIV = b"""<feed xmlns="http://www.w3.org/2005/Atom"
                    xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>https://arxiv.org/abs/2301.00001</id>
    <title>Adaptive models</title>
    <summary>Uniqueness remains open. Future work studies stability.</summary>
    <arxiv:doi>10.123/example</arxiv:doi>
  </entry>
</feed>"""
CROSSREF = json.dumps(
    {
        "message": {
            "items": [
                {
                    "DOI": "10.123/example",
                    "title": ["Adaptive models"],
                    "abstract": "<jats:p>A conjecture concerns stability.</jats:p>",
                    "license": [{"URL": "https://example.org/license"}],
                },
                {"title": [], "license": None},
            ]
        }
    }
).encode()
OPENALEX = json.dumps(
    {
        "results": [
            {
                "id": "https://openalex.org/W42",
                "title": "Model stability",
                "doi": None,
                "abstract_inverted_index": {"challenge.": [2], "A": [0], "stability": [1]},
                "primary_location": {
                    "license": "cc-by",
                    "landing_page_url": "https://example.org/paper",
                },
            },
            {"id": "https://openalex.org/W43", "title": "Missing abstract"},
        ]
    }
).encode()


class LiteratureTests(unittest.TestCase):
    @patch.dict(
        "os.environ",
        {"OAMD_CONTACT": "fixture@example.org", "OPENALEX_API_KEY": "fixture"},
        clear=True,
    )
    @patch.object(literature, "_get")
    def test_providers(self, get):
        get.side_effect = [ARXIV, CROSSREF, OPENALEX]
        records = literature.search("adaptive models", limit=1)
        self.assertEqual([r["source"] for r in records], list(literature.SOURCES))
        self.assertEqual(
            records[0]["abstract"], "Uniqueness remains open. Future work studies stability."
        )
        self.assertIsNone(records[0]["license"])
        self.assertEqual(records[0]["doi"], "10.123/example")
        self.assertEqual(records[1]["abstract"], "A conjecture concerns stability.")
        self.assertEqual(records[1]["url"], "https://doi.org/10.123/example")
        self.assertEqual(records[1]["license"], "https://example.org/license")
        self.assertEqual(records[2]["abstract"], "A stability challenge.")
        self.assertEqual(records[2]["license"], "cc-by")
        self.assertEqual(get.call_args_list[1].args[1]["mailto"], "fixture@example.org")
        self.assertEqual(get.call_args_list[2].args[2]["Authorization"], "Bearer fixture")
        self.assertNotIn("fixture", str(records))

    @patch.object(literature, "_get", return_value=OPENALEX)
    def test_missing_metadata(self, _):
        records = literature.search("models", sources=("openalex",), limit=2)
        self.assertEqual(records[1]["url"], "https://openalex.org/W43")
        self.assertEqual(records[1]["abstract"], "")
        self.assertIsNone(records[1]["license"])

    @patch.object(literature, "_get", side_effect=[ARXIV, b"invalid json"])
    def test_partial_failure(self, _):
        with self.assertWarnsRegex(RuntimeWarning, "crossref"):
            self.assertEqual(len(literature.search("models", sources=("arxiv", "crossref"))), 1)

    @patch.object(
        literature,
        "_get",
        return_value=b"""<feed xmlns="http://www.w3.org/2005/Atom">
        <entry><id>https://arxiv.org/api/errors#invalid</id><title>Error</title></entry>
        </feed>""",
    )
    def test_atom_error(self, _):
        with self.assertRaisesRegex(literature.LiteratureError, "arxiv: API rejected"):
            literature.search("models", sources=("arxiv",))

    @patch.object(literature, "_get", return_value=b"invalid json")
    def test_complete_failure(self, _):
        with self.assertRaisesRegex(literature.LiteratureError, "invalid metadata"):
            literature.search("models", sources=("crossref",))

    @patch.object(literature, "_get")
    def test_invalid_input(self, get):
        for args in [
            ("", {}),
            ("test", {"limit": 0}),
            ("test", {"limit": 101}),
            ("test", {"sources": ("invalid",)}),
        ]:
            with self.assertRaises(ValueError):
                literature.search(args[0], **args[1])
        get.assert_not_called()

    def test_opportunities(self):
        records = list(literature._arxiv(ARXIV)) + list(literature._crossref(CROSSREF))[:1]
        candidates = literature.opportunities(records)
        self.assertEqual([c["score"] for c in candidates], [3, 2, 1])
        self.assertEqual(candidates[0]["evidence"], "Uniqueness remains open.")
        self.assertEqual(candidates[0]["source"], "arxiv")
        self.assertEqual(candidates[0]["url"], "https://arxiv.org/abs/2301.00001")
        self.assertEqual(candidates, literature.opportunities(list(reversed(records))))

    def test_assessment(self):
        records = list(literature._arxiv(ARXIV))
        assessment = literature.assess("uniqueness stability", records)
        self.assertFalse(assessment["novelty_established"])
        self.assertEqual(assessment["related"][0]["query_coverage"], 1.0)
        self.assertEqual(assessment["status"], "prior_work_to_review")
        self.assertEqual(literature.assess("other", records)["status"], "insufficient_evidence")
        self.assertFalse(literature.assess("other", [])["novelty_established"])

    @patch.object(literature.time, "sleep")
    @patch.object(literature, "build_opener")
    def test_retry(self, opener, sleep):
        response = opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b"success"
        opener.return_value.open.side_effect = [
            HTTPError("https://example.org", 429, "limited", {"Retry-After": "4"}, None),
            opener.return_value.open.return_value,
        ]
        self.assertEqual(literature._get("crossref", {}, {}), b"success")
        self.assertEqual(opener.return_value.open.call_count, 2)
        sleep.assert_any_call(4)

    @patch.object(literature.time, "sleep")
    @patch.object(literature, "build_opener")
    def test_long_retry_after_stops(self, opener, _):
        opener.return_value.open.side_effect = HTTPError(
            "https://example.org/api_key=private", 429, "limited", {"Retry-After": "120"}, None
        )
        with self.assertRaisesRegex(literature.LiteratureError, "^crossref: HTTP 429$"):
            literature._get("crossref", {}, {})
        self.assertEqual(opener.return_value.open.call_count, 1)


if __name__ == "__main__":
    unittest.main()
