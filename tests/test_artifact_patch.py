import unittest

from orchestrator.artifact_patch import apply_local_patch, digest, extract_fenced_html, format_diagnostic


class ArtifactPatchTests(unittest.TestCase):
    def test_local_edit_keeps_other_bytes(self):
        source = "before\r\nsize = 24\r\nafter\r\n"
        patch = {"base_sha256": digest(source), "edits": [{"old":"24", "new":"28"}]}
        self.assertEqual(apply_local_patch(source, patch), "before\r\nsize = 28\r\nafter\r\n")
        with self.assertRaisesRegex(ValueError, "different source revision"):
            apply_local_patch(source + "later", patch)

    def test_rejects_ambiguous_anchors_and_full_replacement(self):
        source = "alpha\nrepeat\nrepeat\nomega"
        for old in ("repeat", source):
            patch = {"base_sha256": digest(source), "edits": [{"old":old, "new":"changed"}]}
            with self.assertRaises(ValueError):
                apply_local_patch(source, patch)

    def test_html_structure_blocks_prompt_echo_even_if_browser_hides_it(self):
        html = "<!doctype html>\n<html><script>const string = '<html>';</script></html>"
        self.assertIsNone(format_diagnostic("example.html", html))
        self.assertIsNotNone(format_diagnostic("example.html", "Copied brief\n" + html))
        self.assertIsNotNone(format_diagnostic("example.html", html + html))
        self.assertIsNone(format_diagnostic("example.txt", "Ordinary text"))

    def test_extracts_a_single_complete_html_block_without_copying_surrounding_prose(self):
        html = "<!doctype html>\r\n<html><body>Candidate</body></html>\r\n"
        response = "Here is the checked file.\r\n```html\r\n" + html + "```\r\nFinal notes."
        self.assertEqual(extract_fenced_html("example.html", response), html)
        self.assertIsNone(extract_fenced_html("example.md", response))
        self.assertIsNone(extract_fenced_html("example.html", response + "\n" + response))
        self.assertIsNone(extract_fenced_html("example.html", response + "\n" + html))
        self.assertIsNone(extract_fenced_html("example.html", response.replace("</html>", "")))
