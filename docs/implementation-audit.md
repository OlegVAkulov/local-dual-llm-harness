# Implementation audit

The [base architecture](architecture.md) describes two loops, one for the plan and one for the result. The portable release gateway and the lab gateway currently cover different parts of that design.

| Capability | Portable release | Lab gateway |
| --- | --- | --- |
| Plan Gate | The gateway generates proposals, validates a split, and uses the first usable one. The [public flow](../orchestrator/gateway.py) has no separate, mandatory approval step. | A second model reviews the proposed plan, and a corrected plan can be rechecked. The accepted plan is saved. The plan approval has no durable hash-bound revision record. |
| Roles and modes | Worker requests can overlap. The final writer is the primary backend. | The plan can choose either model as the sole author or assign independent parts. The sole-author route collects two concepts and peer reviews before implementation. Comparative acceptance of two complete solutions remains pending. |
| Quality Gate | Model reviews consume client tool outputs. The release includes the reusable SHA-256-bound [patch validator](../orchestrator/artifact_patch.py). | When a compatible verifier is available, the single-file route stages exact candidate bytes, checks the report hash, requires the relevant evidence, and then requests delivery. Multi-file execution uses client tools. |
| Preservation and iteration | Revisions can be tracked by hashes when the client supplies them. | A technical baseline can survive a failed repair. A concrete defect can trigger a local patch and fresh validation. The current loops use a fixed ceiling and stop when a revision repeats. |
| State and recovery | Conversation and request logs carry evidence. | Work and reports persist and the next client tool message can continue a saved run. There is no complete durable transition log, deterministic restart procedure, or automatic replanning after a design-level failure. |

The roadside replay illustrates a concrete Quality Gate failure. Both models approved the defective revision. An independent browser measurement rejected it. A second replay demonstrated that a strict response format can also withhold a working draft when the requested evidence does not match the frame list. See the [archived evidence](../experiments/01-canvas-car/evidence/README.md).

The first durable state improvement should bind an approved plan, its requirements, and the tool contracts to a plan revision. Then gate transitions against that record, and record evidence against the delivered artifact digest. Replanning, recovery, and adaptive budgets depend on knowing the last confirmed transition and which actions can be safely replayed.
