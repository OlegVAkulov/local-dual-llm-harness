# Security

Report security issues through GitHub’s private vulnerability reporting feature if the repository has it enabled. Avoid attaching raw conversations, file contents, credentials, or full inference logs to public issues.

The gateway is designed for a trusted local client and binds to loopback. It has no API authentication. If another device needs access, use an authenticated tunnel. The gateway forwards tool declarations to the writing model. The client remains responsible for applying its own permissions and approvals when executing tool calls.

Trace files can contain task information. Generated stage prose is opt-in via `PAIR_TRACE_TEXT=1`. Keep `runs/` private. Review generated HTML and code before opening or executing them outside the benchmark’s constrained environment.
