"""Prepare approved public queries and recognize returned source evidence."""

import hashlib
import json
import re
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


WEB_SEARCH = "web_search"
EXA_SEARCH = "mcp__public_web__web_search_exa"
VISUAL_SEARCH = "wikimedia_commons"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
THUMBNAIL_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png"}
USER_AGENT = "LocalDualLLMHarness/0.1 (https://github.com/OlegVAkulov/local-dual-llm-harness)"
LOCAL_REFERENCE = re.compile(r"(?i)(?:[a-z]:[\\/]|(?:file|https?)://|\\\\|\blocalhost\b)")
SOURCE_LINK = re.compile(r"(?im)^\s*(?:URL:\s*|[-*]\s+\[[^\n\]]+\]\()(https?://[^\s)<>]+)")
SEARCH_ERROR = re.compile(r"(?i)^\s*(?:(?:MCP\s+)?error\b|web_provider_|web_fetch_)")
IMPLEMENTATION_TERM = re.compile(r"(?i)\b(?:rendering|shading|tutorials?|implementation|programming|"
                                 r"source\s+code|canvas\s*2d|webgl|javascript)\b")

RESEARCH_PROPOSAL_ROLE = (
    "Decide whether fresh public web research would materially help resolve the cited quality review findings. "
    "Use the original brief and the available evidence. Respect any restriction on external research. "
    "If the review disputes fidelity to real appearance and no image shows the exact feature in question, propose direct "
    "visual references before another correction. Text about how to produce the result is insufficient to judge "
    "what the real subject looks like, even when those technical sources would help implement the correction. "
    "Technical failures and incomplete review formatting do not justify public search. For a purely local defect "
    "or when the evidence is sufficient, return {\"queries\":[]}. Otherwise return only JSON with \"criteria\" as "
    "unresolved criterion numbers (e.g. [2]), \"purpose\" explaining what the model must observe, and "
    "\"reference_kind\". If checking real appearance, set \"reference_kind\":\"visual\" and provide "
    "\"subjects\": a list of up to three short names of actual subjects to photograph, with a viewpoint if helpful. "
    "A subject names something observable in a photo, such as \"red fox side profile\" or \"Gothic flying buttress\". "
    "Prefer a recognizable named example over a broad category. Ask for a whole subject when shape is in dispute. "
    "Do not include the artifact format, implementation language, rendering technique or a tutorial in subjects. "
    "For facts or implementation methods use \"reference_kind\":\"text\" and give short public \"queries\". "
    "Never include private information, local paths, source code, or the original brief in search terms. "
    "Do not repeat earlier queries. Do not invent results."
)
RESEARCH_REVIEW_ROLE = (
    "Independently review the proposed public web research following artifact review. "
    "Judge whether the exact queries would materially help resolve the cited issues for the original brief. "
    "For a visual fidelity defect approve only concrete real subjects that an image search can show directly. "
    "Reject technique, rendering, implementation or software query terms for those defects, even when labeled visual. "
    "Reject unrelated searches, duplicate work, restricted external research, and any term that discloses "
    "private information, code, project files, or the full brief. Return only {\"approved\":true} "
    "if the exact proposed queries and scope are appropriate, otherwise {\"approved\":false}."
)


def public_queries(proposed):
    if proposed is None:
        return []
    if not isinstance(proposed, list) or len(proposed) > 10 or any(
        not isinstance(query, str) or not query.strip() or len(query) > 260
        or len(query.splitlines()) != 1 or LOCAL_REFERENCE.search(query) for query in proposed
    ):
        raise ValueError("Use short public search terms without local paths, URLs, or project data.")
    return list(dict.fromkeys(query.strip() for query in proposed))


def search_tool(offered):
    return next((name for name in (EXA_SEARCH, WEB_SEARCH) if name in offered), None)


def search_calls(tool, queries):
    if tool == WEB_SEARCH:
        return [(tool, {"queries": queries})]
    if tool == EXA_SEARCH:
        return [
            (tool, {"query": query, "numResults": 5,
                    "objective": "Find authoritative public sources relevant to the query."})
            for query in queries
        ]
    raise ValueError("Unrecognized Harness web search tool.")


def review_search_request(proposed, unresolved, previous_queries):
    """Select new public queries explicitly tied to unresolved criteria."""
    if not isinstance(proposed, dict):
        return None
    kind = proposed.get("reference_kind", "text")
    if kind not in ("visual", "text"):
        return None
    try:
        queries = public_queries(proposed.get("subjects" if kind == "visual" else "queries"))
    except ValueError:
        return None
    if kind == "visual" and (len(queries) > 3 or any(IMPLEMENTATION_TERM.search(term) for term in queries)):
        return None
    previous = {query.casefold() for query in previous_queries}
    new = []
    for query in queries:
        if query.casefold() not in previous:
            new.append(query)
            previous.add(query.casefold())
    criteria = proposed.get("criteria")
    purpose = proposed.get("purpose")
    if isinstance(purpose, list) and all(isinstance(item, str) for item in purpose):
        purpose = " ".join(item.strip() for item in purpose)
    if (not new or not isinstance(criteria, list) or not criteria
            or not isinstance(purpose, str) or not purpose.strip() or len(purpose) > 1000):
        return None
    indices = {str(index):index for index in unresolved}
    normalized = []
    for label in criteria:
        index = indices.get(str(label).strip().upper().removeprefix("Q")) if type(label) in {int, str} else None
        if index is None:
            return None
        normalized.append(index)
    result = {"queries":new, "criteria":list(dict.fromkeys(normalized)), "purpose":purpose.strip()}
    if kind == "visual":
        result["reference_kind"] = kind
    return result


def public_source_results(results):
    """Keep only actual linked sources from supported search result formats."""
    sources = []
    for result in results:
        if SEARCH_ERROR.match(result):
            continue
        links = list(dict.fromkeys(SOURCE_LINK.findall(result)))
        if links:
            sources.append({"urls":links[:10], "excerpt":result[:4000]})
    return sources


def visual_selection(text, count):
    """Read source choices, tolerating only identical repeated model output."""
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[-1][:-3].strip()
    decoder = json.JSONDecoder()
    try:
        selection, end = decoder.raw_decode(text)
        remainder = text[end:].strip()
        while remainder:
            repeated, end = decoder.raw_decode(remainder)
            if repeated != selection:
                return []
            remainder = remainder[end:].strip()
    except ValueError:
        return []
    usable = selection.get("usable") if isinstance(selection, dict) else None
    if not isinstance(usable, list) or any(type(index) is not int or not 1 <= index <= count for index in usable):
        return []
    return list(dict.fromkeys(usable))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _commons_read(url, limit):
    opener = build_opener(_NoRedirect)
    with opener.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=8) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Public response exceeds the allowed size")
        return response.headers.get_content_type(), data


def commons_visual_references(queries, destination):
    """Download bounded thumbnails from Commons for independent visual review."""
    sources, errors = [], []
    seen = set()
    for query in public_queries(queries)[:3]:
        params = {
            "action": "query", "generator": "search", "gsrnamespace": 6,
            "gsrsearch": query + " filetype:bitmap", "gsrlimit": 5, "prop": "imageinfo",
            "iiprop": "url|thumbmime", "iiurlwidth": 400, "formatversion": 2, "format": "json",
        }
        try:
            _, raw = _commons_read(f"{COMMONS_API}?{urlencode(params)}", 256 * 1024)
            result = json.loads(raw)
            if result.get("error"):
                raise ValueError("Commons search rejected the query")
            pages = sorted(result.get("query", {}).get("pages", []), key=lambda page: page.get("index", 0))
            found = 0
            for page in pages:
                info = next(iter(page.get("imageinfo", [])), {})
                url = info.get("thumburl", "")
                location = urlsplit(url)
                if (location.scheme != "https" or location.netloc not in THUMBNAIL_HOSTS
                        or not location.path.startswith("/wikipedia/commons/thumb/")
                        or info.get("thumbmime") not in IMAGE_TYPES):
                    continue
                try:
                    mime, data = _commons_read(url, 512 * 1024)
                except (OSError, ValueError) as exc:
                    errors.append({"query": query, "error": str(exc)})
                    continue
                digest = hashlib.sha256(data).hexdigest()
                if not data or mime != info["thumbmime"] or digest in seen:
                    continue
                title = page.get("title", "")
                if not isinstance(title, str) or not title.startswith("File:"):
                    continue
                name = f"{digest}{IMAGE_TYPES[mime]}"
                (destination / name).write_bytes(data)
                sources.append({"query": query, "title": title,
                                "urls": ["https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_"), safe=":")],
                                "image": name, "mime": mime, "sha256": digest})
                seen.add(digest)
                found += 1
                if found == 2:
                    break
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            errors.append({"query": query, "error": str(exc)})
    return sources, errors
