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

Choose the collaboration mode and roles during planning. The selection becomes part of the approved plan and follows the task, available tools, and dependencies.

| Mode | Model A | Model B |
| --- | --- | --- |
| Parallel Execution | Implements one independently actionable unit | Implements a complementary unit |
| Independent Solutions | Produces a complete candidate | Produces a separate candidate from the same input baseline |
| Solver–Verifier | Proposes and reviews a design, then implements the coherent result | Proposes a separate design, reviews the peer design, and inspects actual verification evidence |

The orchestrator schedules dependencies and records useful output from each model. Either model can fill any role.

Use a single author when the important quality criteria span the entire artifact, such as the proportions, motion, and layering of a visual scene. Have both models propose coherent designs independently and exchange critiques before implementation. Give the author the brief, the design evidence, and the original references. Review the resulting artifact against the same criteria at each revision.

## Implementation and acceptance loop

Combine compatible contributions, preserve the exact candidate and its authorship, and examine the integrated result. Cross-review can also catch local defects before assembly. For each repair, record the defect, the changed contribution, the affected acceptance checks, and the results from rerunning them against the new version.

Use reproducible evidence. Visual work can use browser reports and frames at different times and viewports. Financial reconciliation can use deterministic tests, independent totals by currency, and traceability to source rows. Agreement between models adds review evidence. Passing the quality gate requires the applicable checks for the exact delivered version.

In the Canvas experiment, a draft could animate correctly and still lose the roadside details after several seconds. When behavior changes over time, choose checkpoints from the brief and have the verifier capture them. Require both reviewers to cite the observed evidence for each frame. Keep these observations tied to the checked hash and use them to request a local edit.

When feasible, put a measurable condition from the approved plan in the verifier. A failed measurement blocks delivery even if both reviewers approve. The [roadside persistence replay](../experiments/01-canvas-car/results.md#roadside-persistence-replay) demonstrates this distinction.

The local Harness pilot can return from quality review to public research when an unresolved criterion would benefit from external evidence. One model proposes search terms against the original brief and the observations. The other verifies whether the terms are appropriate. The research approval binds the exact terms to the approved plan and candidate hash. Linked search results can inform a confirmed local repair or be supplied in a fresh review of the same candidate. A changed candidate goes through staged checks and independent review again. Tests exercise the path with text and browser frames, including an external search provider, a declined proposal, and an empty result.

The published pilot distinguishes text research from direct visual references. A peer examines actual retrieved images for relevance. Selected images accompany the repair and subsequent review, separately from the candidate frames. [Pilot implementation and prerequisites](harness-pilot.md).

Check the assembled candidate in a staging location before writing or replacing the user-facing artifact. For code, run the available parser or compiler and check the requested entry point. For visual tasks, verify that a frame renders and changes when the task requires animation. If a check fails, give the affected author the exact diagnostic and the current revision. A failed staging check must leave any previously accepted revision available.

## Quality gate rules

| Rule | Required behavior |
| --- | --- |
| Versioned Approval | Bind each approval to a hash of the exact plan or artifact manifest. Record the verifier, criteria, and evidence with that hash. |
| Approval Invalidation | A material change to the scope, interfaces, dependencies, or acceptance criteria requires plan approval again. A changed artifact requires fresh applicable evidence for the new hash. Preserve earlier evidence as history. |
| Evidence-Based Gates | Apply explicit criteria to reproducible tool evidence or checkable sources. Model agreement can guide a repair, but cannot substitute for a required check. |
| Independent Review | Give each reviewer the same task, relevant candidate, and evidence. Collect their own observations before sharing another review or proposed verdict. |
| Best Candidate Preservation | Keep the last accepted artifact separately from new candidates. Preserve the best available diagnostic candidate when no version passed. |
| Adaptive Iterations | Continue while a defect has a testable correction and there is budget. Change approach when work stalls or revisit the plan when its assumptions fail. |

## Persistent state and stop conditions

The target is a persistent state machine with a run ID, the active plan and its approval, assignments, dependencies, revisions and hashes, verification evidence, iteration history, remaining budget, and a reason for each transition. A retry can reuse durable work. Recovery should preserve confirmed tool results and avoid duplicate writes.

```text
NEW → PLANNING → PLAN_REVIEW → PLAN_APPROVED → EXECUTING
    → INTEGRATING → VERIFYING → ACCEPTED → DELIVERED

PLAN_REVIEW → PLAN_REPAIR → PLAN_REVIEW
VERIFYING → REPAIRING → INTEGRATING
EXECUTING | INTEGRATING | VERIFYING | REPAIRING → REPLANNING → PLANNING
```

The orchestrator validates and persists transitions. Models submit plans, contributions, and findings. They do not move the run across a gate directly. In `WAITING_FOR_USER` the run keeps its checkpoint and the question needed to resume. In `RECOVERING` it checks which steps and tool actions actually finished before resuming from a valid state. `BUDGET_EXHAUSTED`, `FAILED`, and `CANCELLED` preserve diagnostics and the last usable candidate without marking it accepted.

| Condition | Transition |
| --- | --- |
| Required checks pass | Deliver the verified revision. |
| An actionable defect has a testable correction | Repair the affected contribution and recheck. |
| Evidence invalidates the plan or shared interface | Preserve the best candidate and return to planning. |
| Work repeats a previous version, quality stops improving, or the budget is exhausted | Preserve the best candidate and report outstanding checks. |
| A material decision requires the user | Save a checkpoint and ask a targeted question. |

Pass count depends on evidence and the configured time, token, or cost budget. Track improvement through concrete checks and keep the best verified revision available when a later candidate regresses.

Track progress per defect and per contribution. A byte-identical result leaves that defect unresolved and should stop identical full-fragment retries. If a local check still fails, switch to a targeted patch, reconsider the interface, or change the assignment. Set a budget for each repair, keep completed work available, and run local checks as soon as their inputs are ready. A long-running repair should delay only the checks that depend on it.

Local patches name the SHA-256 of their base and replace small, exact, unique source spans. Reject ambiguous anchors, overlaps, stale bases, and changes that exceed the locality budget. Verify that a repaired candidate still has the expected document structure before running heavier checks. If a repair introduces a technical regression, continue from the last technical pass while keeping any open quality findings.

## Implementation status

The portable gateway implements parallel work and reviews with a final writer. It includes the reusable [local patch validator](../orchestrator/artifact_patch.py). The lab route applies that validator in its single-file repair loop and uses compatible verifiers on staged candidates before writing the final path. It supports task-selected Solver–Verifier and Parallel Execution. The single-author route runs independent design proposals and cross-review before implementation. Tests cover configurable frame checkpoints and reject approvals without observations for the checked frames. Archive replays cover stale hashes, duplicated HTML, text outside the document, and verification after a small edit. Comparative acceptance of two Independent Solutions, automatic replanning, full checkpoint recovery, and adaptive scheduling within a run budget remain target features. See the [experiment methodology](methodology.md).

Related work includes [Magentic-One's task and progress ledgers](https://arxiv.org/abs/2411.04468), [parallel joins in AutoGen GraphFlow](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/graph-flow.html), and [artifact handoff in Anthropic's harness design](https://www.anthropic.com/research/harness-design-long-running-apps).
