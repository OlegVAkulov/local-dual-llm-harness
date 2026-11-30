# Harness pilot

[`orchestrator/harness_gateway.py`](../orchestrator/harness_gateway.py) publishes the portable universal route used in the lab. The removed diagnostic adapter targeted a historical scene and workspace. The project’s baseline entry point remains [`orchestrator/gateway.py`](../orchestrator/gateway.py).

The pilot binds input evidence, plan approval, staged candidate, and checks to explicit identities and hashes. SQLite retains candidates and model phases. LangGraph can reuse replies from completed participants when a model phase resumes. Complete workflow recovery and adaptive replanning remain open.

## Review and repair

- After the technical pass, reviewers receive the exact candidate source and available frames. A second evidence review can challenge a positive verdict. Confirmed findings drive localized repairs and another instrumented check.
- Each model can propose public queries for unresolved requirements. A peer independently approves the terms against the current plan and candidate. Text research uses a compatible search tool offered by the client.
- For visual fidelity, the models can request direct images of a real subject. The gateway searches Wikimedia Commons for those terms. The other model reviews the actual images for relevance. Only selected JPEG or PNG bytes reach the writer and reviewers, alongside their checksums and source metadata. Candidate frames retain their own labels.
- A complete HTML document returned inside a single wrapper can be recovered after validation. A continuation that repeats or conflicts with the existing document is checked before use. The longer implementation timeout covers both the original write and its continuation.

## Run with an existing Harness adapter

The pilot was exercised with Python 3.12, LangGraph 1.0.10, `langgraph-checkpoint-sqlite` 3.1.3, and LangSmith 0.16.2. It expects two OpenAI-compatible backends on loopback. Install the optional checkpoint packages and configure the backend ports. The lab backends report a context of 98,304 tokens.

```sh
python -m pip install langgraph==1.0.10 langgraph-checkpoint-sqlite==3.1.3 langsmith==0.16.2
PAIR_PILOT_STATE=./runs/pilot PAIR_PILOT_PORT=8000 \
PAIR_PILOT_INKLING_PORT=8080 PAIR_PILOT_BONSAI_PORT=8081 \
python orchestrator/harness_gateway.py
```

Use model ID `dual-inkling-bonsai` with this entry point. The client supplies `X-Harness-Pilot-Session` and `X-Harness-Pilot-Turn` and preserves them across tool callbacks for the turn. A staged verifier takes the candidate text and expected SHA-256, returns the observed hash and check results, and can provide images through the client. Use the verifier and artifact tools available in your adapter. Local session paths and Desktop registration stay in the adapter configuration.

The [Aquarium continuation](../experiments/03-aquarium/README.md) records the observed stage sequence, a reproducible HTML snapshot, and the remaining quality gap.
