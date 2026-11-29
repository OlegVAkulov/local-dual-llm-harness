import unittest

from orchestrator.web_research import public_queries


class WebResearchTests(unittest.TestCase):
    def test_normalizes_only_the_selected_query_terms(self):
        self.assertEqual(public_queries(None), [])
        self.assertEqual(public_queries([" public aquarium reference ", "public aquarium reference"]),
                         ["public aquarium reference"])

    def test_rejects_paths_and_unbounded_or_wrong_shaped_content(self):
        for criteria in (r"C:\Project", [r"C:\Project\brief.md"], ["file:///tmp/brief"],
                         ["localhost test"], ["x" * 261], ["inline\nfull prompt"], [" "]):
            with self.subTest(criteria=criteria):
                with self.assertRaises(ValueError):
                    public_queries(criteria)
