# Evaluating reasoning effort and independent review

## Question

Can an author spend more effort on a difficult step while an independent reviewer detects a stalled approach and prompts a useful correction without user intervention? This protocol will test author effort, review timing, and reviewer effort separately. It leaves the current runtime settings in place.

The pilot currently sends `reasoning_effort=0.7` with thinking enabled for its initial coherent implementation call. General phase calls, including critique and continuation, use `0.1` with thinking disabled. Record the actual request fields for both backends and confirm how each resolves them before comparing changes. Treat labels such as `medium` and `max` as labels until the underlying run parameters are known.

## Local artifact checks

Two contributed Diamond-Square terrain HTML files labeled `medium` and `max` passed Node.js module syntax checks. Both rendered in a local Edge run after loading their respective Three.js versions from their CDNs. Both amplitude controls updated from 14 to 20, and neither run reported JavaScript errors. Desktop and mobile frames were captured.

Isolated tests of the heightmap functions found a checkable defect in the `medium` artifact. At 96 and 192 segments, seeds 42 and 43 returned byte-identical heightmaps. Four available resolutions, 96, 160, 192 and 224, allow fractional subdivision steps. The `max` artifact restricts its resolution to powers of two. At all six tested resolutions it produced matching heightmaps for the same seed and different heightmaps for the two different seeds.

The two artifacts use different Three.js versions, initial seeds and resolution controls. Their original generation requests and effective settings were unavailable. The checks characterize the saved artifacts. A controlled repeat is required to estimate the effect of reasoning effort.

## First compare Bonsai on fixed evidence

Give Bonsai the same approved requirement, candidate HTML, Edge report, and recorded frames twice. Compare current review settings with thinking enabled at the proposed `0.7`, subject to backend support. Use the [Aquarium checkpoint and earlier failure cases](../experiments/03-aquarium/README.md).

- A scene that passes Edge and still has simplified fish silhouettes. Ask the reviewer to locate the visible problem and identify missing evidence.
- A later regression where a glass overlay hides scene details. Ask the reviewer to corroborate the tool failure and localize the cause if the evidence supports it.
- A late desktop frame with a visible tail fork and a mobile frame where the detail is hard to resolve. Ask for independent judgments on shape and overall realism.

Record findings that match the evidence, unsupported findings, the number of useful corrections, and review latency. Keep the candidate and frame labels consistent across modes.

## Run the original Aquarium task

Start new sessions with the same prompt, permitted references, tools, model builds, contexts, and acceptance checks. Inkling authors the file and its repairs. Bonsai reviews the plan and the evidence at its assigned checkpoints. The user supplies no correction during these runs.

| Run | Inkling author effort | Bonsai review |
| --- | --- | --- |
| A | `0.7` | Current checkpoints, `0.1`, thinking disabled |
| B | `0.7` | Proactive intermediate checks, `0.1`, thinking disabled |
| C | Backend-verified `max` if available, otherwise a separately labeled `0.9` trial | Same checkpoints and reviewer settings as B |
| D | Same author settings as C | Same checkpoints, proposed `0.7` with thinking enabled, subject to support |

A→B isolates the effect of intermediate review. B→C varies author effort. C→D varies reviewer effort at the same author setting. The `0.9` trial has its own label. Keep continuation and planning settings matched across runs. A separate comparison can evaluate reasoning during a continuation.

Use the original desktop and mobile checks at 0, 4 and 10 seconds. Record time to a working artifact and to an accepted version, technical regressions, corrected defects, unnecessary interventions, repeated failures, and the cost of review. Repeat ambiguous comparisons and validate the procedure on a different task type.

## Automatic intervention at a checkpoint

A checkpoint carries the exact candidate revision, its changes, and tool results. Bonsai checks these observations against the original requirement. The gateway can continue, request a localized repair, or ask for replanning when evidence contradicts a premise. A repeat of the same verified defect triggers a different approach and preserves the last technically working candidate. A positive verdict stays bound to its checked revision.

For a repeated defect, the reviewer identifies the evidence, the premise that failed, and an applicable test for the next approach. The gateway sends these to the author with the last working candidate. Count the intervention as successful when a fresh check shows the original defect resolved on the changed revision. Longer tasks use observable intermediate results to give the reviewer a chance to alter the next model request. Interrupting an active model request is a separate capability to evaluate.

This is a proposed comparison protocol. The checks are designed around observable steps and artifacts and can run without a user message between steps.
