# Experiment record

29 November 2026. Two RTX 3060 12 GiB cards. Times are wall time from the first user turn unless specified. The Canvas input was the [original prompt](prompt.md). Reference images differed between historical runs. The [reference manifest](reference-sources.json) records the exact inputs, and the [evidence package](evidence/README.md) describes the included files.

[Machine-readable timing table](timings.csv). Empty fields indicate measurements that were not recorded.

| Output | Viewport captures |
| --- | --- |
| SQ-20 v2 single-model control | [HTML](variants/sq20.html), [desktop](screenshots/sq20-desktop.png) |
| Inkling UD-Q8_K_XL single-model control | [HTML](variants/q8.html), [desktop](screenshots/q8-desktop.png) |
| Peer-review visual reference | [Desktop](screenshots/peer-review-desktop.png), [mobile](screenshots/peer-review-mobile.png) |
| Complete parallel run with a duplicate vehicle | [Mobile](screenshots/parallel-failed-mobile.png) |
| Layered run with shared geometry | [Mobile](screenshots/parallel-assisted-mobile.png) |

| Run | First HTML | First browser check | End of turn | Outcome |
| --- | ---: | ---: | ---: | --- |
| SQ-20 v2 single-model reference in Strata | 3:09 | 3:17, pass | 13:15 | Fast comparison. Wheel placement and road-marking direction had visible defects. |
| Inkling UD-Q8_K_XL single-model comparison | 9:53.9 | 10:02.0, pass | 26:11, stopped by user | Better body and wheel placement than SQ-20 in the local review. CPU vision for this run. |
| Inkling Fast + Bonsai, shared chat and peer review | 23:36 | 25:11, pass | 54:52 | Best visual candidate in the local human review. Transport retries lengthened the run. Final save landed before an Inkling abort. |
| Parallel modules, first attempt | Absent | Not run | 2:11.5 | Both models returned their code, but the gateway rejected a response with commentary and two fenced blocks. |
| Parallel modules, complete run | 2:20.9 | 2:27.0, pass | 5:11.8 | Browser checks passed. Human review found wheels above the body and a duplicate vehicle after repair. |
| Parallel modules with shared geometry and layer review | 2:29.7 | 2:36.1, fail | 5:05.9 | The adapter supplied geometry. Both reviewers approved the final frames, while a mobile grass count still reached zero in the browser run. The gateway withheld acceptance. |
| Solver–Verifier with staged acceptance | No new output published | 3:28.7, draft passes Edge | 9:47.7 | Inkling built the candidate. Bonsai rejected its mobile car scale and wheel contact. A full-document repair timed out after 360 s. The gate preserved the previous file. |
| Clean Solver–Verifier repeat with staged acceptance | No output published | 3:01.4, draft passes Edge | 19:27.0 | Both reviewers rejected the first and fourth drafts on car proportions. Two intervening full rewrites introduced syntax and layout regressions. The fourth draft passed Edge, and the visual gate still withheld publication. |

The complete parallel run had 62.832 s of overlap in implementation and 170.886 s across all model phases. The assisted layered run had 62.540 s in implementation and 163.121 s across all phases. Overlap means intersection of backend request times, including prefill and decoding. It is independent of the UI’s token display. During representative concurrent implementation samples both GPUs exceeded 85% utilization. Per-model decoding during implementation of the 5:11.8 run was 43.92 tok/s for Inkling and 40.69 tok/s for Bonsai.

The single-model controls both used a 98,304-token window. SQ-20 v2 ran on both cards with Strata, k8v8 and GPU vision capped at 0.8 megapixels. Q8 used llama.cpp b12588 and a CPU projector. Both controls are based on Inkling 2 Mini. These experiments do not establish a comparison against a larger-parameter model.

## Failures and changes

| Failure | Evidence | Change |
| --- | --- | --- |
| Initial stream timed out waiting for response headers | The gateway buffered output before returning headers, and the client retried. UI throughput also displayed a delivery burst as an implausible generation rate. | Send SSE headers promptly and emit keepalives. Measure decoding at the engines. |
| Inkling process aborted | GGML graph-object pool required 24,077,152 bytes and had 24,076,784. The preceding request used about 50.6K tokens. | Raised the local Inkling graph reserve from 32 to 64 nodes per tensor and enabled supervised restart in the experiment. A 49.7K cached-prefix image probe passed after the patch. The exact abort shape was not reproduced after the patch. |
| Batched tool images were rejected | The client returned multiple text tool results plus one combined image message. | Associate grouped images with tool results in their recorded order. |
| Code was rejected despite a valid final block | The output included prose and two code blocks. Both selected functions later passed a syntax check. | In the diagnostic adapter, extract the last matching block and retry only the missing module once. |
| Early technical PASS missed appearance defects | The Canvas was running, but wheels were above the body and a second car was drawn in the scenery layer. | Diagnostic run captured independent world, vehicle and combined frames. Separate technical and visual findings and recheck after repair. |
| Same-chat feedback appeared out of context | Workers received the latest remark without the previous project details. Another turn sent feedback back into the already completed review phase, so both models reviewed old frames and no file changed. | Provide a chat-local context digest and route new remarks as new work. Reuse actual file and check outputs in parallel review. Disable task-specific dispatch for clean repeats. |
| Client rejected a nested model lookup | The model tried to use the client’s subagent registry to call the already running local backends. The client disallowed those providers in the session. | The gateway owns delegation. Filter nested subagent tools while retaining normal file, browser and verification tools. |

In the staged run the two models started implementation and acceptance planning together, with Bonsai finishing its checklist after 33.5 s. Desk, mobile, and resize checks passed on the exact draft hash `13da4db7d26a26f817badb5b29e3310207739839a608d1f4d35240584cc9f23b`. Bonsai returned a visual defect even though Edge passed and Inkling's review gave approval. The repair requested a full replacement for a localized issue and returned no result before the deadline. No second candidate or browser report was recorded. The first draft had a readable silhouette and roadside objects, while the human-preferred reference still had a more detailed body and foreground. The useful regression case is a short, attributable patch that is tested on a new hash before publication.

The clean repeat started without HTML in the workspace. Revision 2 repeated the brief and contained two documents, with a JavaScript syntax error. Revision 3 rendered the brief before the canvas and pushed the scene below the mobile viewport. Three full-document repairs consumed 14:45.7 in total. Revision 4 restored a technically working scene at 19:08.2, and both reviewers still found that the oversized wheels obscured the body. The workspace remained free of released HTML.

For this sample, the output with shared geometry is **assisted diagnostic evidence**. It shows tool routing, coordination, and a failure caught by checks. It does not establish that the two-model system can independently produce that quality with a general gateway. The public gateway has no path-based dispatch or geometry injection. Its portable build is verified with contract fixtures, and the clean full local re-run is still pending.

## Roadside persistence replay

At 4 and 10 seconds the archived draft lost its foreground details on desktop and mobile. The standard browser check passed. Both visual reviewers approved the draft during a diagnostic replay, and the gateway offered publication. The replay intercepted that offer before any write. [Model replies and report](evidence/README.md)

A subsequent real Edge run measured the proportion of horizontal adjacent pixels with at least 18 RGB levels of contrast in an explicitly supplied rectangle. A minimum ratio of 0.001 was required in the foreground region at 0, 4, and 10 seconds. The defective draft dropped to zero at 4 and 10 seconds on both viewports. The winner retained measurable detail at all six observations. The measure detects loss of structure in the expected region, while visual review still evaluates the objects and overall design.
