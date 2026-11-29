"""Verify an experiment manifest relative to the repository root."""
import hashlib
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parents[1]
default = root / "experiments" / "2026-11-29-canvas-car" / "artifact-sha256.txt"
manifest = (pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else default).resolve()
count = 0
for line in manifest.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    expected, filename = line.split("  ", 1)
    artifact = (root / filename).resolve()
    if not artifact.is_relative_to(root) or not artifact.is_file():
        raise SystemExit(f"Missing or invalid experiment path: {filename}")
    actual = hashlib.sha256(artifact.read_bytes()).hexdigest()
    if actual != expected:
        raise SystemExit(f"SHA-256 mismatch: {filename}")
    count += 1
if not count:
    raise SystemExit("The manifest contains no artifacts.")
print(f"Verified {count} experiment artifacts.")
