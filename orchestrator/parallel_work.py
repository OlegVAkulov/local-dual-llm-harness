"""Plan, review and assemble independent contributions to one requested artifact."""
import hashlib
import json
import re

if __package__:
    from . import artifact_patch
else:
    import artifact_patch


SLOTS = ("[[PART_1]]", "[[PART_2]]")
SLOT_PATTERN = re.compile(r"\[\[PART_\d+\]\]")
PLAN_TOKENS = 8192
IMPLEMENTATION_TOKENS = 12288
REPAIR_TOKENS = 16384
COHERENT_TOKENS = 32768
REPAIR_ROUNDS = 3
PLAN = """For a single-file deliverable return one JSON object:
{"path":"relative/output.ext","interface":"shared names, signatures, coordinate units or data contract",
"template":"complete minimal shell containing [[PART_1]] and [[PART_2]] once each",
"units":[{"work":"first independent role","verify":"observable check"},
{"work":"second independent role","verify":"observable check"}]}.
The template is a compact shell for shared setup, orchestration and calls into the two fragments.
Use exactly two top-level slots. Each author supplies the full definitions of their assigned functions.
Do not add function stubs or placeholders for individual functions. Leave substantive
implementation to the slots. Both parts must be usable immediately with only
the shared interface and available inputs. Choose roles from the task. If the input lists images,
put up to four relevant integer image indices in each unit's references list.
For multiple new files, return {"format":"files","interface":"shared interfaces and deterministic build steps",
"units":[{"work":"role 1","verify":"check","files":["relative/file1.ext"]},
{"work":"role 2","verify":"check","files":["relative/file2.ext"]}]}.
Assign disjoint paths. Use the shared interface to permit independent work. Files produced by running a
generator or tests are verification outputs; assign their generator, not fabricated output files.
Prefer a single author for a coherent scene, design, narrative, or other artifact whose geometry,
style, logic or behavior crosses the proposed boundary. Use
{"mode":"solver-verifier","path":"relative/output.ext","writer":0,"interface":"artifact contract",
"units":[{"work":"produce full artifact","verify":"smoke check"},
{"work":"review the design and inspect actual verification evidence","verify":"explicit observed criteria"}]}.
writer is the index (0 or 1) of the assigned implementer. Both models propose and cross-review
designs before one model integrates and implements. Favor the visual author with suitable tools.
Use parallel parts only if both units can execute without waiting and the shared interface
can be checked.
Use {"mode":"advisory"} for a simple chat reply or when no independent artifact-based split is feasible.
If an available verification tool can inspect the exact output path, add "verification":
{"name":"exact tool name","arguments":{}}. Select arguments by output path. Omit it otherwise.
If correctness or quality changes over time, give the writer and reviewer explicit invariants
that should hold at earlier and later observations. If the verifier supports timeline_seconds,
choose representative checkpoints from the task and supply them in the verification arguments.
When a required visual layer must stay nonempty and the verifier supports structure_probes,
agree on a normalized region that layer occupies and a conservative minimum visible-detail ratio.
Supply the probes in the verification arguments. Give the author the same plan and probe regions."""


def object_from(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[-1][:-3].strip()
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def relative_file(path):
    return bool(isinstance(path, str) and len(path) <= 240 and
            re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]+(?:/[^\\/:*?\"<>|\x00-\x1f]+)*", path) and
            all(part == part.strip() and part not in {".", "..", ".git"} and
                not part.endswith(".") and part.split(".")[0].upper() not in
                {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}
                for part in path.split("/")) and "." in path.split("/")[-1] and
            not any(ord(char) < 32 for char in path))


def valid_plan(plan):
    units = plan.get("units")
    if not (isinstance(plan.get("interface"), str) and plan["interface"].strip()
            and isinstance(units, list) and len(units) == 2 and all(
                isinstance(unit, dict) and all(isinstance(unit.get(key), str) and unit[key].strip()
                                               for key in ("work", "verify")) for unit in units)
            and units[0]["work"].strip().casefold() != units[1]["work"].strip().casefold()):
        return False
    if plan.get("format") == "files":
        if not all(isinstance(unit.get("files"), list) and 0 < len(unit["files"]) <= 12 and
                   all(relative_file(path) for path in unit["files"]) for unit in units):
            return False
        paths = [path.casefold() for unit in units for path in unit["files"]]
        return len(set(paths)) == len(paths) and not any(
            other.startswith(path + "/") for path in paths for other in paths if other != path)
    if plan.get("mode") == "solver-verifier":
        return relative_file(plan.get("path")) and type(plan.get("writer")) is int and plan["writer"] in (0, 1)
    template = plan.get("template")
    return (relative_file(plan.get("path")) and isinstance(template, str) and
            sorted(SLOT_PATTERN.findall(template)) == list(SLOTS) and
            not re.search(r"(?:^|\n)\s*(?://|#|<!--|/\*)\s*\[\[PART_", template))


def save(directory, name, data):
    target = directory / (name + ".json")
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def plan(task, models, ask, directory, progress, *, approved=None, prepare=None, strict=False):
    first, second = models
    contract = PLAN
    if strict:
        contract = contract.replace('{"path":"relative/output.ext"', '{"mode":"parallel","path":"relative/output.ext"', 1)
        contract += ("\nFor this run, state mode explicitly. Use solver-verifier when one unit writes the "
                     "whole artifact and the other checks it. That mode requires writer and no template. "
                     "Use parallel only when each unit contributes a distinct executable fragment. "
                     "In parallel the two literal template slots must be on their own lines outside comments. "
                     "Give both fragments concrete insertion and invocation contracts. Never assign a "
                     "review, an explanation or test findings as one of the executable fragments. "
                     "Include a top-level quality_criteria array for the post-technical review. Each item is "
                     "{\"requirement\":\"one independently observable quality requirement from this brief\","
                     "\"across_observations\":false,\"verification_note\":\"what observation would demonstrate it\"}. "
                     "Set across_observations to the JSON boolean true when the requirement must hold at "
                     "several moments or conditions. The independent brief requirements are mandatory "
                     "and will be included automatically. Use quality_criteria for additional checks, "
                     "including any original requirement omitted from the independent list. "
                     "Return an empty array when the independent list is sufficient. Do not duplicate "
                     "it. Give the verifier "
                     "representative early and late observations for these requirements when it can collect them. "
                     "The pilot handles one output path. Keep the JSON compact.")

    def prepared(answer):
        if answer.get("finish") == "length":
            return {}, "The model response was truncated."
        candidate = object_from(answer.get("text", ""))
        try:
            return (prepare(candidate) if prepare else candidate), ""
        except ValueError as error:
            return {}, str(error)

    progress("Inkling составляет план и общий контракт. Bonsai проверит план перед реализацией.")
    answer = ask(first, contract, task, directory, "plan", PLAN_TOKENS)
    proposal, proposal_error = prepared(answer)
    if proposal.get("mode") == "advisory":
        return None
    progress("Bonsai проверяет выбор режима, общий контракт и критерии приёмки.")
    usable = valid_plan(proposal)
    instructions = ("Return {\"approved\":true} only if the valid proposal satisfies the request and "
                    "the collaboration mode fits the task and its checks. "
                    + ("Audit the original brief directly against the criteria. Reject an omitted or weakened "
                       "quality target even if the technical checks and other criteria are sound. "
                       "Add any missing requirement as a separate criterion with a concrete check. "
                       "Reject a verification approach that cannot collect the required evidence. " if strict else "") +
                    "Reject a split that breaks "
                    "the coherent result. Otherwise return a corrected plan." if usable else
                    "The first response was truncated or structurally invalid. Approval is forbidden. "
                    "Return your own complete corrected plan using the schema above. " + proposal_error)
    candidate = json.dumps(proposal, ensure_ascii=False) if usable else answer.get("text", "")[:3200]
    review = ask(second, contract + "\nYou are the strict reviewer. " + instructions,
                 f"{task}\nProposed plan:\n{candidate}", directory, "plan-review", PLAN_TOKENS)
    decision, review_error = prepared(review)
    approver = second
    chosen = proposal if usable and decision.get("approved") is True else decision
    if chosen is decision and valid_plan(chosen):
        confirmation = ask(first, "Verify the corrected plan against the user brief and shared interface. "
                           + ("Check that the quality criteria cover each material part of the brief. " if strict else "") +
                           "Return only {\"approved\":true} if the mode fits the work and its checks, "
                           "otherwise {\"approved\":false}.",
                           f"{task}\nCorrected plan:\n{json.dumps(chosen, ensure_ascii=False)}",
                           directory, "plan-confirm-correction", 1000)
        if object_from(confirmation.get("text", "")).get("approved") is not True or confirmation.get("finish") == "length":
            chosen = {}
        else:
            approver = first
    if not valid_plan(chosen):
        progress("План не прошёл проверку формата. Запрашиваю короткое исправление.")
        retry = ask(first, contract + "\nRepair the plan. Prior output was invalid, truncated, or rejected. "
                    "Return only complete compact JSON. Never put either fragment in the template.",
                    f"{task}\nEarlier draft:\n{candidate}\nSchema feedback:\n{proposal_error}\n{review_error}"
                    f"\nReview:\n{review.get('text', '')[:1800]}",
                    directory, "plan-repair", PLAN_TOKENS)
        repaired, _ = prepared(retry)
        if valid_plan(repaired):
            final = ask(second, "Strictly verify the supplied structurally valid plan against the task. "
                        + ("Check coverage of the task in quality_criteria. " if strict else "") +
                        "Return only {\"approved\":true} if the mode fits and the contract is sufficient, "
                        "otherwise return {\"approved\":false}.",
                        f"{task}\nRepaired plan:\n{json.dumps(repaired, ensure_ascii=False)}",
                        directory, "plan-review-repair", 500)
            if object_from(final.get("text", "")).get("approved") is True and final.get("finish") != "length":
                chosen = repaired
                approver = second
    if not valid_plan(chosen):
        raise ValueError("Обе модели не согласовали режим работы и проверяемый план.")
    if approved is not None:
        approved(chosen, approver)
    save(directory, "assembly-plan", chosen)
    return chosen


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def assemble(plan, models, parts):
    if plan.get("mode") == "solver-verifier":
        return parts[models[plan["writer"]]]
    replacements = {slot: parts[model] for slot, model in zip(SLOTS, models)}
    return SLOT_PATTERN.sub(lambda match: replacements[match[0]], plan["template"])


def coherent_implementation(task, plan, models, ask, phase, directory, progress, vision, *, unwrap_html=False):
    writer = models[plan["writer"]]
    reviewer = next(model for model in models if model != writer)
    brief = (f"{task}\nDeliverable: {plan['path']}\nAcceptance criteria: {plan['interface']}"
             + (f"\nInstrumented acceptance: {json.dumps(plan['verification'], ensure_ascii=False)}"
                if "verification" in plan else ""))
    progress("Обе модели независимо предлагают цельную концепцию.")
    designs = phase("Propose a complete, coherent design with concrete implementation choices and observable "
                    "quality criteria. Address the difficult relationships across the whole artifact. "
                    "Keep it short and leave full source generation to the implementation phase.",
                    dict.fromkeys(models, brief), directory, "design-proposal", 1600)
    progress("Модели проверяют концепции друг друга перед написанием файла.")
    design_text = {model: designs[model].get("text", "") or "(proposal unavailable)" for model in models}
    reviews = phase("Critique the other model's proposed design against the brief. Identify the most important "
                    "concrete defect or omission, a correction and an observable check. Prioritize "
                    "the overall result and relationships between its parts.",
                    {model: f"{brief}\nOther model's proposal:\n{design_text[other]}"
                     for model, other in zip(models, reversed(models))},
                    directory, "design-review", 1000)
    reviews_text = {model: reviews[model].get("text", "") or "(review unavailable)" for model in models}
    design_evidence = "\n\n".join(f"Proposal by {model}:\n{design_text[model]}\n"
                                  f"Cross-review by {model}:\n{reviews_text[model]}"
                                  for model in models)
    prompt = (f"{brief}\n\nIndependent design evidence:\n{design_evidence}\n\n"
              "Choose and integrate the strongest compatible ideas. Produce one complete working artifact. "
              "Use the supplied reference images where applicable. Return its contents only.")
    role = ("Implement the entire requested deliverable as its single author. Preserve a coherent "
            "design. The submitted proposals and critiques are evidence for your judgment.")
    progress(f"{writer} пишет цельный файл. {reviewer} проверит реальный результат.")
    material = vision(prompt, plan["writer"])
    result = ask(writer, role, material, directory, "coherent-implementation", COHERENT_TOKENS)
    if result.get("finish") == "length":
        result = continue_artifact(result, task, plan, writer, ask, directory, progress)
    if unwrap_html:
        extracted = artifact_patch.extract_fenced_html(plan["path"], result.get("text", ""))
        if extracted:
            result = {**result, "text":extracted}
    artifact = fragment(result, plan, plan["writer"])
    if not artifact:
        raise ValueError("Автор не вернул законченный артефакт. Концепции и рецензии сохранены.")
    return {writer: artifact, reviewer: f"{plan['units'][1 - plan['writer']]['verify']}\n{reviews_text[reviewer]}"}


def continue_artifact(interrupted, task, plan, writer, ask, directory, progress):
    """Complete the original author's response without regenerating the preserved lines."""
    partial = interrupted.get("text", "")
    if re.match(r"^\x60\x60\x60[^\r\n]*\r?\n", partial):
        partial = partial.split("\n", 1)[1]
    prefix, newline, incomplete_line = partial.rpartition("\n")
    if not newline or not prefix.strip():
        return interrupted
    progress("Ответ автора оборвался на лимите. Продолжаю сохранённый файл с последней полной строки.")
    recovery = ask(
        writer,
        "Finish the interrupted single-file deliverable. Output only the missing suffix in a single fenced "
        "code block. Start at the next line after the supplied complete prefix, with exact indentation. "
        "The incomplete line is shown as a hint and must be written in full if needed. Do not repeat, "
        "replace or describe any existing line. Complete all open constructs and the requested behavior.",
        f"{task}\nApproved output: {plan['path']}\nInterface: {plan['interface']}\n"
        f"Complete prefix (join after its last newline):\n{prefix}{newline}\n"
        f"Incomplete line, excluded from the join:\n{incomplete_line}",
        directory, "coherent-continuation", COHERENT_TOKENS,
    )
    if recovery.get("finish") != "stop":
        return interrupted
    suffix = recovery.get("text", "")
    path = plan["path"]
    if path.lower().endswith((".html", ".htm")):
        response = re.sub(r"(</html\s*>)[ \t]*(?=\x60\x60\x60html\r?\n)", r"\1\n", suffix, count=1, flags=re.I)
        complete = (response if not artifact_patch.format_diagnostic(path, response)
                    else artifact_patch.extract_fenced_html(path, response))
        if complete:
            progress("Продолжение вернуло отдельный полный документ. Отправляю его на проверку.")
            return {**recovery, "text":complete}
    if re.match(r"^\x60\x60\x60[^\r\n]*\r?\n", suffix) and suffix.endswith("\n\x60\x60\x60"):
        suffix = suffix.split("\n", 1)[1].rsplit("\n", 1)[0]
    if not suffix.strip() or suffix.lstrip().startswith(prefix.lstrip()):
        return interrupted
    return {**recovery, "text":prefix + newline + suffix}


def fragment(answer, plan=None, index=None):
    code = answer.get("text", "").strip()
    if code.startswith("```") and code.endswith("```"):
        code = code.split("\n", 1)[-1][:-3].strip()
    if not code or answer.get("finish") in {"length", "tool_calls"} or SLOT_PATTERN.search(code):
        return ""
    if plan and plan.get("format") == "files":
        blocks = re.findall(r"^<<<FILE (.+?)>>>\r?\n([\s\S]+?)^<<<END FILE>>>\r?$", code, re.M)
        paths = plan["units"][index]["files"]
        if len(blocks) != len(paths) or {path for path, _ in blocks} != set(paths):
            return ""
    elif plan and re.search(r"(?i)<!doctype\s+html|<html(?:\s|>)", plan.get("template", "")) and re.search(
            r"(?i)<!doctype\s+html|<html(?:\s|>)", code):
        return ""
    return code


REVIEW_FORMAT = ("Respond with exactly one line: PASS, or FIX: followed by the single most important "
                 "observed problem and a concrete correction. Do not return JSON or quote the candidate.")

PATCH_ROLE = ("Return a JSON patch only: {\"base_sha256\":\"the supplied hash\","
              "\"edits\":[{\"old\":\"exact unique source text\",\"new\":\"replacement\"}]}. "
              "Use one to six small edits. Keep unrelated code byte-for-byte; preserve the interface. "
              "Do not repeat instructions, emit a whole document, or edit a different contribution. "
              "If no safe local edit is possible, return an empty edits array.")
PATCH_TOKENS = 2600


def patch_input(source, evidence):
    return f"Base SHA-256: {digest(source)}\nRequired corrections:\n{evidence}\nSource:\n{source}"


def patched_source(source, answer):
    if answer.get("finish") in {"length", "tool_calls"}:
        return source
    try:
        return artifact_patch.apply_local_patch(source, object_from(answer.get("text", "")))
    except ValueError:
        return source


def review_decision(text):
    structured = object_from(text)
    if type(structured.get("fix")) is bool:
        return structured
    first = text.strip().splitlines()
    if first and first[0].strip().upper() == "PASS":
        return {"fix":False}
    if first and (match := re.match(r"^FIX:\s*(\S.*)", first[0].strip(), re.I)):
        return {"fix":True,"evidence":match[1]}
    return {}


def implement(task, plan, models, ask, phase, directory, progress, vision, *, unwrap_html=False):
    if plan.get("mode") == "solver-verifier":
        return coherent_implementation(task, plan, models, ask, phase, directory, progress, vision,
                                       unwrap_html=unwrap_html)
    contract = json.dumps(plan, ensure_ascii=False)
    inputs = {}
    for index, model in enumerate(models):
        unit = plan["units"][index]
        prompt = (f"Implement only this unit: {unit['work']}\nCheck: {unit['verify']}\n"
                  f"Shared interface: {plan['interface']}\n"
                  f"User requirements for reference:\n<brief>\n{task}\n</brief>\n")
        if plan.get("format") == "files":
            prompt += (f"Your exact files: {', '.join(unit['files'])}\nFor each assigned file return a line "
                       "<<<FILE relative/path>>>, then its full literal content, then a line <<<END FILE>>>. "
                       "Return only file blocks, with every assigned path once. Do not generate another plan.")
        else:
            shell = plan["template"].replace(SLOTS[index], "YOUR_FRAGMENT_HERE")
            shell = shell.replace(SLOTS[1-index], "PARTNER_FRAGMENT_HERE")
            prompt += (f"Output type: {plan['path']}\nRead-only outer shell:\n<shell>\n{shell}\n</shell>\n"
                       "Now output only the literal content replacing YOUR_FRAGMENT_HERE. Start directly with the fragment. "
                       "Do not emit a JSON plan, repeat the brief, or reproduce the shell.")
        inputs[model] = vision(prompt, index)
    role = ("Carry out your assigned implementation or verification work in the required output format. "
            "Respect the shared interface and deliver executable code for code files. "
            "Omit explanations and Markdown fencing.")
    progress("Обе модели одновременно пишут свои части по согласованному контракту.")
    outputs = phase(role, inputs, directory, "implementation", IMPLEMENTATION_TOKENS)
    parts = {model: fragment(outputs[model], plan, index) for index, model in enumerate(models)}
    for index, model in enumerate(models):
        if not parts.get(model):
            answer = ask(model, role + " Prior attempt was incomplete. Keep your fragment compact.",
                         inputs[model], directory, "implementation-retry", REPAIR_TOKENS)
            parts[model] = fragment(answer, plan, index)
    start = max(result["started_at"] for result in outputs.values())
    end = min(result["ended_at"] for result in outputs.values())
    save(directory, "implementation-metrics", {"overlap_seconds": round(max(end - start, 0), 3)})
    if not all(parts.values()) or len(set(parts.values())) != len(models):
        raise ValueError("Шлюз не получил два разных завершённых фрагмента.")
    progress("Обе модели независимо проверяют фрагмент напарника.")
    review_inputs = {model: f"{task}\n{contract}\nPartner fragment:\n{parts[other]}"
                     for model, other in zip(models, reversed(models))}
    review_role = "Independently review the partner contribution against the shared contract and brief. " + REVIEW_FORMAT
    reviews = phase(review_role, review_inputs, directory, "cross-review", 2400)
    reviewed = {model: review_decision(result.get("text", "")) for model, result in reviews.items()}
    missing = {model: review_inputs[model] for model in models if not reviewed.get(model)}
    if missing:
        progress("Повторяю только перекрёстное ревью, для которого не получен вердикт.")
        retries = phase(review_role, missing, directory, "cross-review-retry", 2400)
        reviewed.update({model: review_decision(result.get("text", "")) for model, result in retries.items()})
    save(directory, "review-decisions", reviewed)
    if not all(reviewed.get(model) for model in models):
        progress("Одно из ревью не завершилось. Сохраняю черновик для инструментальной проверки.")
    seen = {model:{parts[model]} for model in models}
    for attempt in range(REPAIR_ROUNDS):
        decisions = {model: reviewed.get(other, {}) for model, other in zip(models, reversed(models))}
        repairs = {model: patch_input(parts[model], decisions[model].get("evidence", ""))
                   for model in models if decisions[model].get("fix")}
        if not repairs:
            break
        suffix = f"-{attempt + 1}" if attempt else ""
        progress("Авторы исправляют замечания к своим частям.")
        results = phase(PATCH_ROLE, repairs, directory, "cross-review-repair" + suffix, PATCH_TOKENS)
        repaired = {}
        for model, result in results.items():
            updated = fragment({"text":patched_source(parts[model], result)}, plan, models.index(model))
            if updated and updated not in seen[model]:
                seen[model].add(updated)
                parts[model] = updated
                other = next(name for name in models if name != model)
                repaired[other] = f"{task}\n{contract}\nUpdated partner fragment:\n{updated}"
            else:
                progress(f"Правка от {model} не дала новой завершённой версии.")
        if not repaired:
            break
        progress("Перепроверяю фрагменты, изменённые после ревью.")
        verdicts = phase(review_role, repaired, directory, "cross-review-after-repair" + suffix, 2400)
        reviewed.update({model: review_decision(result.get("text", "")) for model, result in verdicts.items()})
        save(directory, "review-after-repair" + suffix, reviewed)
    return parts


def record(directory, plan, models, parts, revision):
    if not all(parts.get(model) for model in models) or len(set(parts.values())) != len(models):
        raise ValueError("Для сборки нужны два разных авторских фрагмента.")
    contents = assemble(plan, models, parts)
    save(directory, f"revision-{revision}", {
        "path": plan["path"], "sha256": digest(contents),
        "mode": plan.get("mode", "parallel-parts"),
        "artifact_author": models[plan["writer"]] if plan.get("mode") == "solver-verifier" else None,
        "contributions": {model: {"sha256": digest(parts[model]), "content": parts[model]} for model in models},
    })
    return contents


def record_files(directory, plan, models, parts, revision):
    files = {}
    manifest = {}
    for index, model in enumerate(models):
        result = fragment({"text":parts[model]}, plan, index)
        if not result:
            raise ValueError("Один из авторов не вернул полный набор назначенных файлов.")
        blocks = dict(re.findall(r"^<<<FILE (.+?)>>>\r?\n([\s\S]+?)^<<<END FILE>>>\r?$", result, re.M))
        files.update(blocks)
        manifest.update({path:{"sha256":digest(content), "model": model} for path, content in blocks.items()})
    save(directory, f"revision-{revision}", {"files":manifest})
    return files, manifest
