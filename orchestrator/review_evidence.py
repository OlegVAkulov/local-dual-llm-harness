"""Turn independent review observations and tool results into repair evidence."""


CORROBORATION_ROLE = (
    "Verify the supplied finding against the actual evidence for this exact artifact. "
    "Confirm only the same observed failure, in the same direction and at the same observation. "
    "Use the cited evidence and do not infer a failure from a proposed correction or from source alone. "
    "Respond with exactly CONFIRMED if the evidence demonstrates the finding. "
    "Respond with exactly UNPROVEN if the evidence is absent, ambiguous, or contradicts it."
)


def review_claims(verdicts):
    """Preserve the reviewer and observation so a claim can be checked independently."""
    return {model: {"description": answer["evidence"], "observation": answer.get("observation")}
            for model, answer in verdicts.items() if answer.get("fix") is True
            and isinstance(answer.get("evidence"), str) and answer["evidence"].strip()}


def confirmed_claims(claims, confirmations, models):
    """A claimant's own reply cannot corroborate their observation."""
    if len(models) != 2 or models[0] == models[1]:
        raise ValueError("Exactly two independent reviewers are required")
    peers = dict(zip(models, reversed(models)))
    findings = []
    for claimant, claim in claims.items():
        confirmation = confirmations.get(peers[claimant], {})
        if confirmation.get("finish") == "stop" and confirmation.get("text", "").strip() == "CONFIRMED":
            if claim["description"] not in findings:
                findings.append(claim["description"])
    return findings


def has_instrument_failure(report, candidate_sha):
    """A tool failure must describe a failed check for the version being repaired."""
    checks = report.get("checks")
    if report.get("status") != "fail" or report.get("sha256") != candidate_sha or not isinstance(checks, list):
        return False
    failures = [check["failures"] for check in checks if isinstance(check, dict)
                and isinstance(check.get("failures"), list)]
    return any(isinstance(reason, str) and reason.strip() for group in failures for reason in group)
