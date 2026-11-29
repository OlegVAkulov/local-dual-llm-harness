# GitHub release preparation

- Repository: [OlegVAkulov/local-dual-llm-harness](https://github.com/OlegVAkulov/local-dual-llm-harness)
- Branch: `release/local-dual-llm-v0.1`
- About: Two local LLMs, two affordable GPUs, one chat. Open experiments on parallel work, cross-review, and tool verification.

Suggested Topics:

```text
local-llm multi-agent llm-ensemble collective-intelligence multi-gpu llama-cpp inference rtx-3060 agentic-ai benchmarks
```

The release contains the portable gateway, setup and test method, original prompt, measured timings, generated HTML, viewport captures, selected experiment traces, and reference photos with verified source terms. The results record both successes and known failures. Credentials, private machine paths, internal host addresses, unrelated conversations, and weights stay outside the release.

## Publish an update

The publishing command is intended for maintainers using this repository's release branch. Stage only the source, notes, or experiment artifacts that have been reviewed for publication. Inspect images visually before staging them. The command checks the staged content and runs tests, artifact hash checks, and backend previews from that exact snapshot. It then commits, pushes to the release branch, and verifies the remote commit. It can also validate without publishing.

```bash
git add -- docs/architecture.md
python3 scripts/publish.py --check
python3 scripts/publish.py --message "Document the verified design change"
```

If a commit was created but the push failed, use `python3 scripts/publish.py --resume` with a clean index. The command resumes a single commit on top of the remote branch and uses a regular Git push.
