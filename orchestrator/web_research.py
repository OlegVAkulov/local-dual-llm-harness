"""Prepare public search terms for the native Harness web tool."""

import re


WEB_SEARCH = "web_search"
LOCAL_REFERENCE = re.compile(r"(?i)(?:[a-z]:[\\/]|file://|\\\\|\blocalhost\b)")


def public_queries(proposed):
    if proposed is None:
        return []
    if not isinstance(proposed, list) or len(proposed) > 10 or any(
        not isinstance(query, str) or not query.strip() or len(query) > 260
        or len(query.splitlines()) != 1 or LOCAL_REFERENCE.search(query) for query in proposed
    ):
        raise ValueError("Use short public search terms without local paths, URLs, or project data.")
    return list(dict.fromkeys(query.strip() for query in proposed))
