"""Check an explicitly staged release and publish it to the project branch."""

import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BRANCH = "release/local-dual-llm-v0.1"
REF = f"refs/heads/{BRANCH}"
ORIGIN = "https://github.com/OlegVAkulov/local-dual-llm-harness.git"
TEXT_TYPES = {".cjs", ".csv", ".html", ".js", ".json", ".md", ".mjs", ".patch", ".py", ".txt", ".yaml", ".yml"}
ROOT_FILES = {".gitattributes", ".gitignore", "CHANGELOG.md", "LICENSE",
              "README.md", "README.ru.md", "SECURITY.md"}
PUBLIC_DIRS = {"configs", "docs", "experiments", "orchestrator", "scripts", "tests"}
EDGE_CHECK_FILES = {"scripts/html-edge-tool.mjs", "scripts/canvas-edge-check.cjs", "tests/test_html_edge_tool.mjs"}
PRIVATE_PATTERNS = [
    ("private host address", r"\b(?:192\.168|10\.(?:\d{1,3})|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"),
    ("local user path", r"(?i)(?:[a-z]:[\\/](?:Users[\\/]|Inkling Chat\b)|/home/[a-z][\w.-]*/)"),
    ("token or key", r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|"
     r"hf_[A-Za-z0-9]{25,}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----)"),
]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def changed(*args):
    return [name.decode("utf-8") for name in git("diff", "--no-renames", "--diff-filter=ACM",
                                                "--name-only", "-z", *args).split(b"\0") if name]


def check_public(path, content):
    parts = PurePosixPath(path).parts
    if path not in ROOT_FILES and not (len(parts) > 1 and parts[0] in PUBLIC_DIRS):
        raise SystemExit(f"Path is outside the public project layout: {path}")
    extension = PurePosixPath(path).suffix.lower()
    if any(re.search(r"(?i)(?:^\.|password|credential|private|secret|raw[-_]?trace|парол)", part)
           for part in parts) and path not in ROOT_FILES:
        raise SystemExit(f"Review potentially private filename: {path}")
    if extension == ".png" and len(parts) == 4 and parts[0] == "experiments" and parts[2] == "screenshots":
        if not content.startswith(b"\x89PNG\r\n\x1a\n") or len(content) > 5_000_000:
            raise SystemExit(f"Invalid or oversized PNG: {path}")
        return
    if extension in {".jpg", ".jpeg"} and len(parts) == 4 and parts[0] == "experiments" and parts[2] == "references":
        if not content.startswith(b"\xff\xd8\xff") or not content.endswith(b"\xff\xd9") or len(content) > 5_000_000:
            raise SystemExit(f"Invalid or oversized reference JPEG: {path}")
        return
    if (path not in ROOT_FILES and extension not in TEXT_TYPES) or len(content) > 2_000_000:
        raise SystemExit(f"Unsupported file or size: {path}")
    text = content.decode("utf-8-sig")
    for label, pattern in PRIVATE_PATTERNS:
        if re.search(pattern, text):
            raise SystemExit(f"Review {label} in {path}")


def verify_snapshot(paths):
    with tempfile.TemporaryDirectory() as temp:
        git("checkout-index", "--all", "--prefix=" + Path(temp).as_posix() + "/")
        manifests = sorted(Path(temp).glob("experiments/*/artifact-sha256.txt"))
        if not manifests:
            raise SystemExit("Missing experiment manifests.")
        checks = [("scripts/verify_experiment.py", str(manifest)) for manifest in manifests]
        for arguments in (
            ("-m", "unittest", "discover", "-s", "tests"),
            *checks,
            ("scripts/run_backend.py", "inkling-fast", "--print"),
            ("scripts/run_backend.py", "bonsai-27b", "--print"),
        ):
            subprocess.run([sys.executable, "-B", *arguments], cwd=temp, check=True)
        if EDGE_CHECK_FILES.intersection(paths):
            subprocess.run(["node", "--test", "tests/test_html_edge_tool.mjs"], cwd=temp, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true", help="Check the staged snapshot without committing")
    modes.add_argument("--message", help="Check, commit, and publish the staged snapshot")
    modes.add_argument("--resume", action="store_true", help="Recheck and publish one existing local commit")
    args = parser.parse_args()
    if git("remote", "get-url", "--push", "origin").decode().strip() != ORIGIN:
        raise SystemExit("Unexpected push target.")
    if git("symbolic-ref", "HEAD").decode().strip() != REF:
        raise SystemExit(f"Check out {BRANCH} first.")

    head = git("rev-parse", "HEAD").decode().strip()
    staged = git("diff", "--cached", "--name-only", "-z")
    if args.resume and staged:
        raise SystemExit("Unstage pending changes before resuming a push.")
    if not args.resume and not staged:
        raise SystemExit("Stage only the reviewed files intended for publication.")
    baseline = git("ls-remote", "--exit-code", "origin", REF).split()[0].decode()
    if args.resume:
        if git("rev-list", "--parents", "-1", head).decode().split() != [head, baseline]:
            raise SystemExit("Resume requires a single local commit on top of the public branch.")
        paths = changed(baseline, head)
        git("diff", "--check", baseline, head, "--", ".", ":(exclude)*.patch")
    else:
        if head != baseline:
            raise SystemExit("The local and public branch differ. Review the history or use --resume.")
        paths = changed("--cached")
        git("diff", "--cached", "--check", "--", ".", ":(exclude)*.patch")

    for path in paths:
        spec = f"{head}:{path}" if args.resume else f":{path}"
        mode = git("ls-tree", head, "--", path) if args.resume else git("ls-files", "--stage", "--", path)
        if not mode.startswith((b"100644 ", b"100755 ")):
            raise SystemExit(f"Only regular files can be published: {path}")
        check_public(path, git("show", spec))

    snapshot = git("write-tree")
    verify_snapshot(paths)
    if snapshot != git("write-tree") or head.encode() != git("rev-parse", "HEAD").strip():
        raise SystemExit("The staged snapshot or branch changed during validation.")
    if args.check:
        print("Staged snapshot verified.")
        return
    if args.message:
        subprocess.run(["git", "commit", "-m", args.message], cwd=ROOT, check=True)
    if snapshot != git("rev-parse", "HEAD^{tree}"):
        raise SystemExit("The commit contents differ from the checked snapshot.")
    subprocess.run(["git", "push", "origin", f"HEAD:{REF}"], cwd=ROOT, check=True)
    published = git("ls-remote", "--exit-code", "origin", REF).split()[0]
    if published != git("rev-parse", "HEAD").strip():
        raise SystemExit("GitHub does not report the expected commit.")
    print(f"Published and verified {published.decode()}.")


if __name__ == "__main__":
    main()
