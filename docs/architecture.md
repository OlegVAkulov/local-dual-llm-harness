# Architecture and experiment method

The single chat and its client retain the work history and execute local tools. The gateway runs two local models concurrently when there is independent work. It receives the actual tool results from the same chat, and uses them to run a new review rather than deciding from model claims alone. One writer integrates changes to a shared file.

```mermaid
flowchart TD
    A[User request and chat context] --> B[Shared brief and available evidence]
    B --> C[Worker A proposes and executes a part]
    B --> D[Worker B proposes and executes a part]
    C --> E[Cross-review and integration]
    D --> E
    E --> F[Client runs relevant checks]
    F --> G[Both models review the actual evidence]
    G --> H{Acceptance criteria met?}
    H -->|Yes| I[One reply and artifact]
    H -->|Repair or blocker| E
```

The gateway bounds review dispatch per turn, shares a compact digest derived from that chat, and records durations for each backend request. Repair and checking happen through the client’s usual tool loop. The generic runtime has no built-in benchmark prompt, artifact filename, scene geometry, or per-task grading rules. The benchmark evaluator’s rubric is separate from the system prompt.

For a fair comparison, freeze the prompt, reference set, context, reasoning budget, available tools and acceptance rubric. Run the single-model and two-model systems against the same inputs. Record first artifact, first passing check, user-visible completion, technical and qualitative defects, and the total and per-phase overlap. Include failed attempts, retries, and externally assisted variants. Repeat on unfamiliar tasks of multiple kinds before making a general performance claim.

For follow-up questions, verify that both workers receive the prior artifact and a meaningful task. Measure whether they complete useful independent work after the client reads files or returns verification evidence. A second active GPU is useful evidence of overlap, while request logs and artifacts show what each model produced.

Related designs include [Magentic-One's task and progress ledgers](https://arxiv.org/abs/2411.04468), [parallel joins and message filtering in AutoGen GraphFlow](https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/graph-flow.html), and [Anthropic's separation of generation, evaluation and artifact handoff](https://www.anthropic.com/research/harness-design-long-running-apps).
