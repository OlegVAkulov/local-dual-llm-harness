# Archived experiment evidence

The [winner trajectory](winner-trajectory.json) records the completed tool calls and timings in the original session. The [defective intermediate revision](../variants/peer-review-roadside-regression.html) is the exact input that lost roadside details. It is included to make the regression reproducible.

The [failed visual gate replay](visual-gate-replay.json) records that both models approved the defective revision while the instrumented replay was withholding real writes. The [Inkling response](visual-gate-inkling.json) and [Bonsai response](visual-gate-bonsai.json) preserve the original model text. Local screenshot paths in reports are replaced with file names. The [instrumented winner](foreground-winner.json) and [instrumented regression](foreground-regression.json) contain the measured Edge results for both viewports. The [winner](../screenshots/foreground-winner-mobile-10s.png) and [defective](../screenshots/foreground-regression-mobile-10s.png) 10-second mobile frames show the difference.

The [reference manifest](../reference-sources.json) lists the eight original images and checksums. The references directory contains the seven images whose source pages confirm the [Unsplash License](https://unsplash.com/license). The source page for 01-car-light.jpg could not be independently verified during release preparation, so that image is represented by its source and original digest in the manifest.

The [Edge replay runner](../replay-edge.js) takes the installed Playwright module path, an output directory, a mode such as `staged:0,4,10`, and a JSON array of normalized probes. Feed the HTML through standard input. The archived probe used `{"label":"foreground detail","region":[0.05,0.8,0.95,0.97],"min_edge_ratio":0.001}`.
