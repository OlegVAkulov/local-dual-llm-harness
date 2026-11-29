# Iterative Dual-LLM Collaboration with Quality Gates

Two local models collaborate through a single chat. The orchestrator manages work, verification, and recovery. The client supplies the conversation and executes its tools. The design applies to a visual artifact, a multi-file reconciliation tool, or another task with verifiable outputs.

```mermaid
flowchart TD
    U[Task and available evidence] --> P
    subgraph Planning[Planning loop]
        P[Develop plan and propose a split] --> R[Independent plan review]
        R --> G{Plan gate}
        G -->|Repairable objection| P
    end
    G -->|Approved| D[Assign work and dependencies]
    D --> A[Execute unit A]
    D --> B[Execute unit B]
    subgraph Acceptance[Implementation and acceptance loop]
        A --> I[Integrate contributions]
        B --> I
        I --> V[Cross-review and tool verification]
        V --> Q{Quality gate}
        Q -->|Concrete defect| X[Repair the affected contribution]
        X --> I
    end
    Q -->|Plan invalidated| P
    Q -->|Accepted| O[Deliver the verified version]
    Q -->|No progress or budget exhausted| S[Preserve the best candidate and report limits]
    G -->|Input or decision required| H[Ask the user and preserve state]
    Q -->|Input or decision required| H
```

## Planning loop

Record the expected result, acceptance checks, required inputs, and the shared interfaces. One model proposes a plan and the other independently tests its feasibility. The plan gate requires a valid scope, explicit dependencies, and a way to integrate and verify the result. A corrected plan is reviewed again before it changes active assignments.

Choose roles for the task. Parallel implementation fits work with independent parts. Independent candidates fit tasks where separate solutions can be evaluated on the same evidence. Implementation plus independent verification fits indivisible edits. The verifier can prepare checks concurrently when its inputs already exist. The orchestrator schedules dependencies and records useful output from each model.

## Implementation and acceptance loop

Combine compatible contributions, preserve the exact candidate and its authorship, and examine the integrated result. Cross-review can also catch local defects before assembly. For each repair, record the defect, the changed contribution, the affected acceptance checks, and the results from rerunning them against the new version.

Use reproducible evidence. Visual work can use browser reports and frames at different times and viewports. Financial reconciliation can use deterministic tests, independent totals by currency, and traceability to source rows. Agreement between models adds review evidence. Passing the quality gate requires the applicable checks for the exact delivered version.

Check the assembled candidate in a staging location before writing or replacing the user-facing artifact. For code, run the available parser or compiler and check the requested entry point. For visual tasks, verify that a frame renders and changes when the task requires animation. If a check fails, give the affected author the exact diagnostic and the current revision. A failed staging check must leave any previously accepted revision available.

## Persistent state and stop conditions

The target is a persistent state machine with a run ID, the active plan and its approval, assignments, dependencies, revisions and hashes, verification evidence, iteration history, remaining budget, and a reason for each transition. A retry can reuse durable work. Recovery should preserve confirmed tool results and avoid duplicate writes.

| Condition | Transition |
| --- | --- |
| Required checks pass | Deliver the verified revision. |
| An actionable defect has a testable correction | Repair the affected contribution and recheck. |
| Evidence invalidates the plan or shared interface | Preserve the best candidate and return to planning. |
| Work repeats a previous version, quality stops improving, or the budget is exhausted | Preserve the best candidate and report outstanding checks. |
| A material decision requires the user | Save a checkpoint and ask a targeted question. |

Pass count depends on evidence and the configured time, token, or cost budget. Track improvement through concrete checks and keep the best verified revision available when a later candidate regresses.

Track progress per defect and per contribution. A byte-identical result leaves that defect unresolved and should stop identical full-fragment retries. If a local check still fails, switch to a targeted patch, reconsider the interface, or change the assignment. Set a budget for each repair, keep completed work available, and run local checks as soon as their inputs are ready. A long-running repair should delay only the checks that depend on it.

## Implementation status

The portable gateway implements parallel work and reviews with a final writer. The lab assembly route adds approved plans, deterministic assembly, manifests with authors and hashes, and bounded repair rounds. Dynamic role assignment across planning stages, automatic replanning, full recovery from a checkpoint, and progress-based iteration within a run budget remain target features. See the [experiment methodology](methodology.md).

Related work includes [Magentic-One's task and progress ledgers](https://arxiv.org/abs/2411.04468), [parallel joins in AutoGen GraphFlow](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/graph-flow.html), and [artifact handoff in Anthropic's harness design](https://www.anthropic.com/research/harness-design-long-running-apps).
