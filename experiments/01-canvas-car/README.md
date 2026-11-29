# Canvas car experiment · 2026-11-29

- [Original Russian prompt](prompt.md) and [configuration](configuration.json).
- [Results and errors](results.md), [timings](timings.csv), and [artifact hashes](artifact-sha256.txt).
- [Human-preferred result in the original peer-review run](car.html) and [desktop frame](screenshots/peer-review-desktop.png).
- [SQ-20](variants/sq20.html) and [Q8](variants/q8.html) single-model controls.
- [Failed parallel result](variants/parallel-failed-visual.html) and [assisted layered result](variants/parallel-assisted.html).

The supplied HTML files are the recorded artifacts. They can be opened locally. The source prompt is unmodified. Historical runs differed in auxiliary images and scaffolding. The original reference images are outside this package, so an exact pixel-for-pixel reproduction of those inputs is unavailable.

## Repeat the peer-review experiment

1. Start the [pinned Inkling and Bonsai backends](../../docs/hardware.md) on separate GPUs and confirm both report 98,304 context tokens. Use the public gateway in its original writer-and-reviewer mode with a tool-capable client.
2. Put the [prompt](prompt.md) in a fresh workspace. The [reference manifest](reference-sources.json) lists eight public photo sources and the dimensions and SHA-256 hashes of our local JPEGs. Retrieve photos from their source pages and prepare copies at the recorded dimensions. If the bytes differ, record the hashes of your copies. Keep published HTML out of the test workspace.
3. Submit the prompt through the client. Allow file writes and browser checks. Save the first working HTML, a verified revision, and captures at 1440×900 and 390×844. Check motion over time and after resize, wheel contact, and the persistence of foreground objects. Record client and backend versions, elapsed time, tool failures, and whether both models contributed to the final artifact.

This recreates the model profile and evaluation workflow. The archived winner used a specific Harness session, photo encodings, and transport retries. Output and elapsed time can vary on a repeat. Use the published winner and baselines as comparison artifacts.
