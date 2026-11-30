import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from orchestrator import web_research

from orchestrator.web_research import (
    EXA_SEARCH, WEB_SEARCH, public_queries, public_source_results, review_search_request, search_calls, search_tool,
)


class WebResearchTests(unittest.TestCase):
    def test_normalizes_only_the_selected_query_terms(self):
        self.assertEqual(public_queries(None), [])
        self.assertEqual(public_queries([" public aquarium reference ", "public aquarium reference"]),
                         ["public aquarium reference"])

    def test_rejects_paths_and_unbounded_or_wrong_shaped_content(self):
        for criteria in (r"C:\Project", [r"C:\Project\brief.md"], ["file:///tmp/brief"], ["https://example.com/"],
                         ["localhost test"], ["x" * 261], ["inline\nfull prompt"], [" "]):
            with self.subTest(criteria=criteria):
                with self.assertRaises(ValueError):
                    public_queries(criteria)

    def test_offered_tools_and_approved_query_arguments(self):
        queries = ["first public topic", "second public topic"]
        self.assertIsNone(search_tool({"search"}))
        self.assertEqual(search_tool({WEB_SEARCH}), WEB_SEARCH)
        self.assertEqual(search_calls(WEB_SEARCH, queries), [(WEB_SEARCH, {"queries": queries})])
        self.assertEqual(search_tool({WEB_SEARCH, EXA_SEARCH}), EXA_SEARCH)
        calls = search_calls(EXA_SEARCH, queries)
        self.assertEqual([tool for tool, _ in calls], [EXA_SEARCH, EXA_SEARCH])
        self.assertEqual([args["query"] for _, args in calls], queries)
        self.assertTrue(all("objective" in args and "numResults" in args for _, args in calls))

    def test_review_can_only_search_new_terms_for_unresolved_criteria(self):
        proposal = {"queries":["Past term", "New topic", "new topic"], "criteria":[2],
                    "purpose":"Compare the observed result to a public reference."}
        valid = review_search_request(proposal, {2}, ["past term"])
        self.assertEqual(valid["queries"], ["New topic"])
        self.assertEqual(review_search_request({**proposal,"criteria":["2", "Q2", 2]}, {2}, [])["criteria"], [2])
        self.assertEqual(review_search_request({**proposal,"purpose":["Compare the render.", "Check the silhouette."]},
                                               {2}, [])["purpose"], "Compare the render. Check the silhouette.")
        for change in ({"criteria":[1]}, {"criteria":[True]}, {"queries":["past term"]},
                       {"queries":[r"C:\project\brief.md"]}, {"purpose":""}):
            self.assertIsNone(review_search_request({**proposal, **change}, {2}, ["past term"]))

    def test_requires_linked_sources_instead_of_provider_errors(self):
        markdown = "Sources:\n- [Native source](https://example.com/reference)"
        exa = "Title: Exa source\nURL: https://example.net/reference\nText: observed details"
        error = "Error: request failed\nURL: https://provider.example/help"
        self.assertEqual([row["urls"] for row in public_source_results([markdown, exa, error, "No results."])],
                         [["https://example.com/reference"], ["https://example.net/reference"]])

    def test_visual_reference_kind_is_bound_to_unresolved_criteria(self):
        request = {"subjects": ["red fox side profile"], "criteria": [2],
                   "purpose": "Observe the disputed shape.", "reference_kind": "visual"}
        self.assertEqual(review_search_request(request, {2}, []),
                         {"queries": request["subjects"], "criteria": [2],
                          "purpose": request["purpose"], "reference_kind": "visual"})
        self.assertIsNone(review_search_request({**request, "subjects": ["fox shading Canvas 2D"]}, {2}, []))
        self.assertIsNone(review_search_request({**request, "subjects": []}, {2}, []))
        self.assertIsNone(review_search_request({**request, "reference_kind": "other"}, {2}, []))

    def test_visual_provider_archives_only_supported_commons_thumbnails(self):
        valid_url = "https://thumb.wikimedia.org/wikipedia/commons/thumb/x/sample.jpg"
        invalid_url = "https://thumb.wikimedia.org.example.net/wikipedia/commons/thumb/x/sample.jpg"
        data = b"fixture image"
        pages = [{"title": "File:Sample reference.jpg",
                  "imageinfo": [{"thumburl": url, "thumbmime": "image/jpeg"}]}
                 for url in (invalid_url, valid_url)]
        response = json.dumps({"query": {"pages": pages}}).encode()
        with TemporaryDirectory() as folder, patch.object(web_research, "_commons_read", side_effect=[
            ("application/json", response), ("image/jpeg", data)
        ]) as read:
            sources, errors = web_research.commons_visual_references(["subject view"], Path(folder))
            self.assertFalse(errors)
            source, = sources
            self.assertEqual(source["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual((Path(folder) / source["image"]).read_bytes(), data)
            self.assertEqual(source["urls"], ["https://commons.wikimedia.org/wiki/File:Sample_reference.jpg"])
            requested, thumbnail = [call.args[0] for call in read.call_args_list]
            self.assertEqual(parse_qs(urlsplit(requested).query)["gsrsearch"], ["subject view filetype:bitmap"])
            self.assertEqual(thumbnail, valid_url)

    def test_visual_selection_accepts_only_agreeing_in_range_choices(self):
        self.assertEqual(web_research.visual_selection('{"usable":[1]}{"usable":[1]}', 2), [1])
        for output in ('{"usable":[1]}{"usable":[2]}', '{"usable":[0]}', '{"usable":[true]}', '{"usable":[3]}'):
            self.assertEqual(web_research.visual_selection(output, 2), [])
