"""Turn independent review observations and tool results into repair evidence."""

import re


QUALITY_ROLE = (
    "Review result quality independently after the technical verifier. Check each approved requirement "
    "against the supplied observations. Give exactly one line per requirement, in order. "
    "Use Q1 PASS F1,F2: concrete visible or measured observations. "
    "Use Q1 FIX F2: actual defect, where it appears, and a localized correction. "
    "Use Q1 UNPROVEN: evidence still needed. Use E labels for actual tool results. "
    "For a series criterion, a PASS must cite at least two observations and every supplied frame when frames are present. "
    "Name the relevant object, behavior or value and what is actually observed. "
    "For qualitative criteria, compare visible or measurable characteristics to the requested quality "
    "and any supplied references. An artifact can work and still visibly fail the required fidelity or style. "
    "Use FIX for a concrete visible contradiction of a qualitative requirement and state a local correction. "
    "Use UNPROVEN when the evidence is missing or genuinely ambiguous. Preserve any conditions or optional "
    "wording from the original requirement. Never infer that external references were used from appearance. "
    "For a combined criterion, check every requested property separately before writing its verdict. "
    "A successful render, correct format, or recognizable objects do not establish a distinct fidelity "
    "or quality target. Name the observed characteristics that meet its requested level. "
    "If your own description identifies a quality shortfall, report it as FIX. If you can show only "
    "part of the criterion, use UNPROVEN and identify the missing comparison. "
    "Check completeness, quality and persistence, including required details that are invisible or absent. "
    "Do not treat rendering, overall appearance, source intent, or the technical PASS as proof of a separate "
    "requirement. Report missing evidence honestly. No headers, Markdown, or extra lines."
)

_OBSERVATION = r"[EF]\d+(?:-[EF]\d+)?"
_QUALITY_LINE = re.compile(
    rf"Q(\d+) (PASS|FIX|UNPROVEN)(?: ({_OBSERVATION}(?:[,/]\s*{_OBSERVATION})*))?:\s*(\S.*)"
)


def normalize_quality_criteria(criteria):
    if not isinstance(criteria, list) or not criteria:
        return None
    requirements = set()
    normalized_criteria = []
    for criterion in criteria:
        if not isinstance(criterion, dict):
            return None
        requirement = criterion.get("requirement")
        if not isinstance(requirement, str) or not requirement.strip() or len(requirement.splitlines()) != 1:
            return None
        normalized = requirement.strip().casefold()
        if normalized in requirements:
            return None
        requirements.add(normalized)
        across = criterion.get("across_observations")
        legacy = criterion.get("evidence")
        if type(across) is bool:
            scope = "series" if across else "point"
        elif "across_observations" not in criterion and legacy in ("point", "series"):
            scope = legacy
        else:
            return None
        item = {"requirement":requirement.strip(), "evidence":scope}
        note = criterion.get("verification_note", legacy)
        if isinstance(note, str) and note.strip() and note not in ("point", "series"):
            item["verification_note"] = note.strip()
        normalized_criteria.append(item)
    return normalized_criteria


def brief_quality_criteria(criteria, brief):
    """Keep the independent criteria and their verifiable anchors in the original brief."""
    normalized = normalize_quality_criteria(criteria)
    if normalized is None:
        return None
    source = " ".join(brief.split())
    for raw, criterion in zip(criteria, normalized):
        quote = raw.get("quote")
        if not isinstance(quote, str) or not quote.strip() or " ".join(quote.split()) not in source:
            return None
        if not criterion.get("verification_note"):
            return None
        criterion["brief_quote"] = quote.strip()
    return normalized


def observation_ids(raw_ids, valid_ids):
    ids = []
    for token in re.split(r"[,/]\s*", raw_ids or ""):
        if not token:
            continue
        first, separator, last = token.partition("-")
        if first not in valid_ids:
            return None
        if not separator:
            ids.append(first)
            continue
        if last not in valid_ids or first[0] != last[0]:
            return None
        start, end = int(first[1:]), int(last[1:])
        if start >= end:
            return None
        ids.extend(f"{first[0]}{index}" for index in range(start, end + 1))
    return ids if len(ids) == len(set(ids)) else None


def quality_verdict(text, criteria, frame_count, tool_count):
    """Check complete, explicitly cited review of the approved quality criteria."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != len(criteria):
        return {}
    frame_ids = {f"F{number}" for number in range(1, frame_count + 1)}
    valid_ids = frame_ids | {f"E{number}" for number in range(1, tool_count + 1)}
    checks = []
    for number, (line, criterion) in enumerate(zip(lines, criteria), 1):
        match = _QUALITY_LINE.fullmatch(line)
        if not match or int(match[1]) != number:
            return {}
        _, outcome, raw_ids, detail = match.groups()
        ids = observation_ids(raw_ids, valid_ids)
        if ids is None or (outcome in ("PASS", "FIX") and not ids):
            return {}
        if outcome == "PASS" and criterion["evidence"] == "series":
            if len(ids) < 2 or not frame_ids <= set(ids):
                return {}
        checks.append({"criterion":criterion["requirement"], "outcome":outcome,
                       "observations":ids, "detail":detail})
    defect = next((check for check in checks if check["outcome"] == "FIX"), None)
    if defect:
        return {"fix":True, "checks":checks, "evidence":(
                    defect["criterion"] + " [" + ",".join(defect["observations"]) + "] " + defect["detail"]),
                "frames":[int(label[1:]) for label in defect["observations"] if label.startswith("F")]}
    return {"fix":None if any(check["outcome"] == "UNPROVEN" for check in checks) else False,
            "checks":checks}


CORROBORATION_ROLE = (
    "Verify the supplied finding against the actual evidence for this exact artifact. "
    "Confirm only the same observed failure, in the same direction and at the same observation. "
    "Use the cited evidence and do not infer a failure from a proposed correction or from source alone. "
    "Respond with exactly CONFIRMED if the evidence demonstrates the finding. "
    "Respond with exactly UNPROVEN if the evidence is absent, ambiguous, or contradicts it."
)


POSITIVE_AUDIT_ROLE = (
    "Audit the positive reviews for unjustified acceptance of a material quality claim using the original brief "
    "and the actual observations. Separate technical success from the specified degree of fidelity or accuracy. "
    "For visual work, consider whether shapes, textures, light, colors, proportions and motion actually meet "
    "the stated level. Identify an observable contradiction or missing proof only if supported. "
    "Claims about using outside references require an actual record. Respect optional requirements. "
    "Reply SUPPORTED if the prior PASS observations establish each material requirement. Otherwise reply one "
    "or more lines like Q1 FIX F1,F3: visible defect and local correction, or Q1 UNPROVEN: missing proof. "
    "Use exact criterion numbers and actual observation labels. No headers or extra text."
)


def challenge_quality_verdict(previous, audit, criteria, frame_count, tool_count):
    """Preserve passing checks except for challenges that cite available observations."""
    changes = {}
    indices = {str(index):index for index in range(1, len(criteria) + 1)}
    for line in audit.splitlines():
        line = line.strip()
        match = _QUALITY_LINE.fullmatch(line)
        if not match or match[2] == "PASS":
            continue
        index = indices.get(match[1])
        if index is not None and index not in changes:
            if quality_verdict("Q1 " + line.split(" ", 1)[1], [criteria[index - 1]], frame_count, tool_count):
                changes[index] = line
    if not changes:
        return previous
    lines = []
    for index, check in enumerate(previous["checks"], 1):
        labels = ",".join(check["observations"])
        lines.append(changes.get(index, f"Q{index} PASS {labels}: {check['detail']}"))
    return quality_verdict("\n".join(lines), criteria, frame_count, tool_count)


def review_claims(verdicts):
    """Preserve the reviewer and observation so a claim can be checked independently."""
    return {model: {"description": answer["evidence"], "observation": answer.get("observation"),
                    "frames":answer.get("frames")}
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
