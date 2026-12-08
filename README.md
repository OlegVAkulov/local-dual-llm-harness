# Local Dual LLM Harness

[Русская версия](README.ru.md)

> Can two affordable GPUs running independent local LLMs collaborate to produce better results than a single larger model?

Могут ли две бюджетные видеокарты с независимыми локальными моделями совместно выдавать более качественный результат, чем одна большая модель?

The project tests that question with open prompts, comparable inputs, real artifacts, and documented failures. Its focus is **joint execution**: two local models take distinct pieces of a real task, cross-review their work, and use tool evidence to verify the result. Discussion and voting alone cannot show that both models contributed to a working artifact.

Run two local OpenAI-compatible model servers behind one endpoint. The one-chat workflow lets Inkling work in the open project while Bonsai reviews the plan, saved files, and verification evidence. The gateway also provides a parallel collaboration mode and an experimental gated pilot. [One-chat configuration](docs/peer-review.md)

The example is a self-contained Canvas animation. The gateway does not recognize its filename or inject a scene, task-specific roles, assets, or an expected output path. The example includes earlier diagnostic runs that did use specialized scaffolding. Their results are labeled separately.

The target design is **Iterative Dual-LLM Collaboration with Quality Gates**. It has two evidence-driven loops for approving a plan and accepting a checked result. Roles follow the task, and each revision preserves its evidence and authorship. [Architecture and implementation status](docs/architecture.md).

[Project write-up on LinkedIn (in Russian)](https://www.linkedin.com/feed/update/urn:li:activity:7533062057471045633/)

For an applied example of version-bound verification, see Work1C. It links development tasks to source revisions, checks in a designated 1C test database, and the extension delivered to the developer. [Work1C public documentation](https://github.com/OlegVAkulov/work1c-product)

## Qwen4 on Basalt Peer

A separate lab run used a single Qwen4-35B-A3B NVFP4 model across RTX 5060 Ti and RTX 3060 with patched Basalt 0.7.1. It tested a 500,000-token window and completed a live Harness turn after compaction. [Qwen4 launch and results](https://github.com/OlegVAkulov/basalt-mixed-gpu-inference/blob/main/docs/qwen4-peer-500k.md)

## Run locally

Use Python 3.10+ and two already configured local inference servers. Each must expose `POST /v1/chat/completions`. The readiness probe expects llama.cpp-style `GET /props` from each backend. The resulting API binds to `127.0.0.1` and expects a compatible chat or agent client to maintain history and execute tools. Browser and filesystem tools belong to that client.

Default upstreams: `http://127.0.0.1:8080` with model ID `inkling-fast`, and `http://127.0.0.1:8081` with model ID `bonsai-27b`. Configure those APIs first. To check a different deployment, set the environment variables below before starting the gateway.

```bash
python3 orchestrator/gateway.py
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/v1/models
curl -fsS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"local-dual","messages":[{"role":"user","content":"Compute 17+25 and independently check the answer."}],"max_tokens":768}'
```

| Variable | Default |
| --- | --- |
| `PAIR_PRIMARY_URL`, `PAIR_SECONDARY_URL` | `http://127.0.0.1:8080`, `http://127.0.0.1:8081` |
| `PAIR_PRIMARY_MODEL`, `PAIR_SECONDARY_MODEL` | `inkling-fast`, `bonsai-27b` |
| `PAIR_MODEL`, `PAIR_PORT` | `local-dual`, `8000` |
| `PAIR_CONTEXT` | `98304`, expected context for each backend |
| `PAIR_WORKFLOW` | `universal`. Set `peer-review` for one-chat author and reviewer. |
| `PAIR_RUNS` | `runs/`, private local stage metrics |
| `PAIR_TRACE_TEXT` | Unset. Set to `1` to store generated stage text locally. |

Configure one OpenAI-compatible provider in your agent client. Use base URL `http://127.0.0.1:8000/v1`, model `local-dual`, and the context configured on both servers. For a client on a different machine, forward the loopback port over SSH. A filename submitted to an agent client is read by its local file tool, then the gateway receives the returned text.

The reference hardware was two NVIDIA RTX 3060 cards with 12 GiB each. See [hardware and setup](docs/hardware.md) and the [machine-readable backend configurations](configs/backends.json).

## Experiments

- [01 · Canvas car](experiments/01-canvas-car/README.md). Published prompt, HTML, frames, timings, and failures from real runs.
- [02 · Financial reconciliation](experiments/02-financial-reconciliation/prompt.md). A multi-file Python benchmark with synthetic CSV data. The first measured run reached nine workspace files and passed independent checks. [Timings and findings](experiments/02-financial-reconciliation/results.md)
- [03 · Aquarium](experiments/03-aquarium/README.md). Visual reference search, four repairs with Edge checks, and the saved checkpoint.
- [Harness pilot](docs/harness-pilot.md). Optional gateway with durable phases, versioned candidates, and review-driven visual research.
- [Planned effort and reviewer comparison](docs/effort-reviewer-evaluation.md). Aquarium protocol for testing author effort and automatic intermediate reviews.
- [Architecture](docs/architecture.md) and [experiment method](docs/methodology.md).
- [Measured timings, failures, and fixes](experiments/01-canvas-car/results.md).

![Desktop frame of the peer-review result](experiments/01-canvas-car/screenshots/peer-review-desktop.png)

Open the HTML files locally. They contain their own Canvas code and request no external assets. The optional pilot code and the saved Aquarium checkpoint are available alongside the one-chat workflow.

```bash
python3 -B -m unittest discover -s tests -v
python3 -B scripts/verify_experiment.py
```

Reproductions, failure cases, and improvements are welcome via issues or pull requests. Include the backend revisions, effective flags, GPU settings, verification outcome, and whether both contributions reached the final artifact.
