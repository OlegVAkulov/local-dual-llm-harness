"""Decode the native Harness workspace-write scope carried in a session reminder."""

import json
from pathlib import Path
import re


_DIRECTORY = re.compile(r'^Current working directory: ("(?:[^"\\]|\\.)*")\.$', re.M)
_SCOPE = re.compile(r'^Current DSH file policy: workspace-write\..*?session workspace: '
                    r'("(?:[^"\\]|\\.)*")\.', re.M)


def writable_workspace(reminder):
    """Require the working directory and client write scope to identify the same existing directory."""
    reminder = reminder.replace("\r\n", "\n")
    folder = _DIRECTORY.search(reminder)
    scope = _SCOPE.search(reminder)
    if folder is None or scope is None:
        return None
    working = Path(json.loads(folder[1]))
    allowed = Path(json.loads(scope[1]))
    if not (working.is_absolute() and allowed.is_absolute()):
        return None
    try:
        actual = working.resolve(strict=True)
        if actual == allowed.resolve(strict=True) and actual.is_dir():
            return actual
    except OSError:
        pass
    return None
