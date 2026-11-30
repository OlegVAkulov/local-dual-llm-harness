"""Version-bound, exact local edits and a standalone HTML structure check."""

from hashlib import sha256
from html.parser import HTMLParser
import re


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def apply_local_patch(source, proposal):
    if not isinstance(proposal, dict) or proposal.get("base_sha256") != digest(source):
        raise ValueError("patch targets a different source revision")
    edits = proposal.get("edits")
    if not isinstance(edits, list) or not 1 <= len(edits) <= 6:
        raise ValueError("expected one to six local edits")
    spans = []
    old_lines = new_lines = old_chars = new_chars = 0
    for edit in edits:
        if not isinstance(edit, dict):
            raise ValueError("invalid edit")
        old, new = edit.get("old"), edit.get("new")
        if not isinstance(old, str) or not isinstance(new, str) or not old.strip() or old == new:
            raise ValueError("edit must replace a nonempty exact anchor")
        start = source.find(old)
        if start == -1 or source.find(old, start + 1) != -1:
            raise ValueError("edit anchor must occur exactly once")
        end = start + len(old)
        spans.append((start, end, new))
        old_lines += old.count("\n") + 1
        new_lines += new.count("\n") + 1
        old_chars += len(old)
        new_chars += len(new)
    budget = min(120, max(1, (source.count("\n") + 1) // 3))
    if (old_lines > budget or new_lines > min(160, budget + 35) or old_chars >= len(source)
            or old_chars > min(16000, max(80, len(source) // 3))
            or new_chars > min(20000, max(400, len(source) // 2))):
        raise ValueError("edit exceeds the local patch budget")
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError("edit anchors overlap")
    updated = source
    for start, end, new in reversed(spans):
        updated = updated[:start] + new + updated[end:]
    if updated == source:
        raise ValueError("patch did not change the source")
    return updated


class StandaloneHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.roots = 0
        self.ends = 0
        self.doctypes = 0
        self.outside = None

    def handle_decl(self, decl):
        if decl.lower().startswith("doctype"):
            self.doctypes += 1

    def handle_starttag(self, tag, attrs):
        if tag == "html":
            self.roots += 1

    def handle_endtag(self, tag):
        if tag == "html":
            self.ends += 1

    def handle_data(self, data):
        if data.strip() and self.roots == self.ends and self.outside is None:
            self.outside = self.getpos()[0]


def format_diagnostic(path, contents):
    if not path.lower().endswith((".html", ".htm")):
        return None
    parser = StandaloneHTML()
    parser.feed(contents.lstrip("\ufeff"))
    parser.close()
    if parser.roots != 1 or parser.ends != 1 or parser.doctypes > 1:
        return "Expected a single complete HTML document."
    if parser.outside is not None:
        return f"Text outside the HTML document at line {parser.outside}."
    return None


def extract_fenced_html(path, response):
    """Return bytes as text from the unique complete HTML block in a model response."""
    if not path.lower().endswith((".html", ".htm")) or not format_diagnostic(path, response):
        return None
    delimiters = list(re.finditer(r"(?m)^```[^\r\n]*", response))
    if len(delimiters) != 2 or delimiters[1][0].strip() != "```":
        return None
    if delimiters[0][0].strip().casefold() not in {"```html", "```"}:
        return None
    start = response.find("\n", delimiters[0].end())
    if start < 0:
        return None
    candidate = response[start + 1:delimiters[1].start()]
    outside = response[:delimiters[0].start()] + response[delimiters[1].end():]
    if re.search(r"(?i)<!doctype\s+html|<html(?:\s|>)", outside) or format_diagnostic(path, candidate):
        return None
    return candidate
