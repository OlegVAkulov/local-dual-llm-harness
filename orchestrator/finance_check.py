"""Independent verification of the financial reconciliation benchmark."""

import argparse
import csv
import io
import json
import os
import re
import secrets
import shlex
import subprocess
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path


BRIEF: Path | None = None
HOST: str | None = None
SOURCES = {"invoices.csv", "payments.csv", "reconcile.py", "test_reconcile.py", "report.md", "README.md"}
OUTPUTS = ("reconciliation.csv", "exceptions.csv", "summary.json")
INVOICE_FIELDS = ("invoice_id", "customer", "currency", "amount", "due_date", "status")
PAYMENT_FIELDS = ("payment_id", "date", "customer", "currency", "amount", "invoice_id")
INVOICE_METRICS = ("matched_net", "applied", "receivable", "overdue", "overpayment")
CURRENCY_METRICS = (
    "active_invoices", "gross_receipts", "refunds", "net_receipts", "applied",
    "receivables", "overdue", "overpayments", "unallocated", "unmatched",
)
PLACEHOLDERS = {"{invoices}", "{payments}", "{as_of}", "{output_dir}"}
DEFAULT_COMMAND_ARGS = ("--invoices", "{invoices}", "--payments", "{payments}",
                        "--as-of", "{as_of}", "--output-dir", "{output_dir}")
MAX_PAYLOAD = 512 * 1024
MAX_RESULT = 2 * 1024 * 1024
ORIGINAL_DATE = "2026-11-30"
ZERO = Decimal("0")

# This broker is trusted and runs outside the candidate namespaces. Only the
# fixed commands below can enter a sandbox, and source content is always data.
REMOTE_BROKER = r'''
import json
import os
import re
import resource
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

OUTPUTS = ("reconciliation.csv", "exceptions.csv", "summary.json")
MAX_OUTPUT = 128 * 1024
os.umask(0o077)

def runtime_mounts():
    python = Path(sys.executable).resolve()
    library = Path(sysconfig.get_path("stdlib"))
    mounts = {str(python): "/usr/bin/python3", str(library): str(library)}
    for path in (python, *sorted((library / "lib-dynload").glob("*.so"))):
        result = subprocess.run(
            ["/usr/bin/ldd", str(path)], capture_output=True, text=True, timeout=3
        )
        for line in result.stdout.splitlines():
            fields = line.strip().split()
            if not fields:
                continue
            filename = fields[2] if len(fields) > 2 and fields[1] == "=>" else fields[0]
            if not filename.startswith(("/lib/", "/lib64/", "/usr/lib/")):
                continue
            mounts[filename] = filename
            if filename.startswith("/usr/lib/"):
                mounts[filename + "|loader"] = filename.removeprefix("/usr")
    return [argument for source, target in mounts.items()
            for argument in ("--ro-bind", source.split("|", 1)[0], target)]

def apply_limits():
    for kind, value in (
        (resource.RLIMIT_CPU, 7), (resource.RLIMIT_AS, 512 * 1024 * 1024),
        (resource.RLIMIT_FSIZE, MAX_OUTPUT), (resource.RLIMIT_NOFILE, 48),
        (resource.RLIMIT_NPROC, 256), (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(kind, (value, value))

def sandbox(stage, output, args, mounts):
    command = [
        "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent",
        "--new-session", "--cap-drop", "ALL", "--clearenv",
        "--setenv", "HOME", "/tmp", "--setenv", "TMPDIR", "/tmp",
        "--setenv", "PATH", "/usr/bin", "--setenv", "LC_ALL", "C.UTF-8",
        "--size", "8388608", "--tmpfs", "/tmp", "--dev", "/dev",
        *mounts, "--ro-bind", str(stage), "/work", "--chdir", "/work",
    ]
    if output:
        for name in OUTPUTS:
            supplied_output = output / name
            supplied_output.touch(exist_ok=False)
            command += ["--bind", str(supplied_output), f"/work/out/{name}"]
    command += ["--", "/usr/bin/python3", "-B", "-E", "-s", "-S", *args]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                timeout=10, preexec_fn=apply_limits,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "details": "Время выполнения в bwrap истекло."}
        stderr.seek(0, os.SEEK_END)
        stderr.seek(max(0, stderr.tell() - 4096))
        log = stderr.read(4096).decode("utf-8", errors="replace")
        return {"ok": result.returncode == 0, "details": log[-3600:],
                "returncode": result.returncode}

def main():
    payload = json.load(sys.stdin)
    mounts = runtime_mounts()
    with tempfile.TemporaryDirectory(prefix="harness-finance-") as temporary:
        root = Path(temporary)
        results = {}
        for case in ("baseline", "repeat", "changed"):
            stage = root / case
            stage.mkdir()
            (stage / "out").mkdir()
            for name in OUTPUTS:
                (stage / "out" / name).touch()
            inputs = payload["cases"][case]
            for name, data in (
                ("reconcile.py", payload["program"]), ("test_reconcile.py", payload["tests"]),
                ("invoices.csv", inputs["invoices"]), ("payments.csv", inputs["payments"]),
            ):
                (stage / name).write_bytes(data.encode("utf-8"))
            if case == "baseline":
                tests = sandbox(stage, None, ["-m", "unittest", "discover", "-p", "test_reconcile.py"], mounts)
                match = re.search(r"(?m)^Ran (\d+) tests? in ", tests["details"])
                skipped = re.search(r"skipped=(\d+)", tests["details"])
                if not tests["ok"] or not match or int(match[1]) <= int(skipped[1] if skipped else 0):
                    return {"failed": "tests", "details": tests["details"]}
                results["test_count"] = int(match[1]) - int(skipped[1] if skipped else 0)
            mapping = {"{invoices}": "/work/invoices.csv", "{payments}": "/work/payments.csv",
                       "{as_of}": inputs["as_of"], "{output_dir}": "/work/out"}
            args = ["reconcile.py", *(mapping.get(arg, arg) for arg in payload["args"])]
            output = root / (case + "-files")
            output.mkdir()
            execution = sandbox(stage, output, args, mounts)
            if not execution["ok"]:
                return {"failed": case, "details": execution["details"]}
            files = {}
            for name in OUTPUTS:
                with (output / name).open("rb") as stream:
                    data = stream.read(MAX_OUTPUT + 1)
                if not 0 < len(data) <= MAX_OUTPUT:
                    return {"failed": case, "details": "Пустой или слишком большой файл " + name}
                files[name] = data.decode("utf-8")
            results[case] = files
        return results

try:
    result = main()
except Exception as error:
    result = {"failed": "sandbox", "details": type(error).__name__ + ": " + str(error)[:300]}
print(json.dumps(result, ensure_ascii=False))
'''


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Дублированный ключ JSON: {key}")
        result[key] = value
    return result


def read_csv(content, required):
    reader = csv.DictReader(io.StringIO(content.removeprefix("\ufeff"), newline=""), strict=True)
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or not set(required) <= set(fields):
        raise ValueError("Несовместимые поля CSV: " + ", ".join(required))
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("Строка CSV имеет лишние или пропущенные значения.")
    return rows


def encode_csv(fields, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def input_differences(name, actual, expected):
    failures = []
    if len(actual) != len(expected):
        failures.append(f"{name}: ожидалось {len(expected)} записей, получено {len(actual)}.")
    for number, (got, wanted) in enumerate(zip(actual, expected), start=1):
        if got.keys() != wanted.keys():
            failures.append(f"{name}: запись {number}, поля расходятся с утверждённым ТЗ.")
        else:
            for field, value in wanted.items():
                if got[field] != value:
                    failures.append(f"{name}: запись {number}, поле {field}, "
                                    f"ожидалось {value[:80]!r}, получено {got[field][:80]!r}.")
        if len(failures) >= 8:
            break
    return failures[:8]


def money(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(f"Ожидалось точное десятичное число, получено {type(value).__name__}")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Денежные суммы должны быть конечными.")
    return result


def add_payment(rows, payment_id, day, customer, currency, amount, invoice_id):
    rows.append(dict(zip(PAYMENT_FIELDS, (payment_id, day, customer, currency, amount, invoice_id))))


def changed_case(invoices, payments):
    invoice_rows = [*invoices, {
        "invoice_id": "INV-111", "customer": "OMEGA", "currency": "EUR",
        "amount": "125.57", "due_date": "2026-12-01", "status": "ACTIVE",
    }]
    payment_rows = [dict(row) for row in payments]
    amount = str(Decimal(secrets.randbelow(3001) + 1001) / 100)
    add_payment(payment_rows, "X01", "2026-12-01", "OMEGA", "EUR", amount, "INV-111")
    payment_rows.append(dict(payment_rows[-1]))
    add_payment(payment_rows, "X02", "2026-11-30", "ZETA", "RUB", "5.10", "INV-110")
    add_payment(payment_rows, "X02", "2026-11-30", "ZETA", "RUB", "7.11", "INV-110")
    add_payment(payment_rows, "X03", "2026-12-02", "OMEGA", "EUR", "125.57", "INV-111")
    add_payment(payment_rows, "X04", "2026-11-31", "ALFA", "RUB", "1.10", "INV-101")
    add_payment(payment_rows, "X05", "2026-12-01", "ALFA", "RUB", "bad", "INV-101")
    add_payment(payment_rows, "X06", "2026-12-01", "ZETA", "RUB", "-0.13", "INV-110")
    add_payment(payment_rows, "X07", "2026-12-01", "", "RUB", "1.10", "INV-101")
    return {"as_of": "2026-12-01", "invoices": encode_csv(INVOICE_FIELDS, invoice_rows),
            "payments": encode_csv(PAYMENT_FIELDS, payment_rows)}


def oracle(invoices, payments, as_of):
    cutoff = date.fromisoformat(as_of)
    lookup = {row["invoice_id"]: row for row in invoices}
    out = {}
    exceptions = Counter()
    payments_by_id = defaultdict(list)
    matched = defaultdict(list)
    customers = defaultdict(dict)
    totals = defaultdict(lambda: dict.fromkeys(CURRENCY_METRICS, ZERO))

    def exception(row, code):
        exceptions[row["payment_id"], row["invoice_id"], code] += 1

    for row in payments:
        try:
            day = date.fromisoformat(row["date"])
        except ValueError:
            exception(row, "INVALID_DATE")
            continue
        if day > cutoff:
            exception(row, "AFTER_CUTOFF")
            continue
        if any(not row[field] for field in ("payment_id", "customer", "currency", "amount")):
            exception(row, "MISSING_FIELD")
            continue
        try:
            money(row["amount"])
        except (InvalidOperation, ValueError):
            exception(row, "INVALID_AMOUNT")
            continue
        payments_by_id[row["payment_id"]].append(row)

    for rows in payments_by_id.values():
        payment, *duplicates = rows
        if any(row != payment for row in duplicates):
            for row in rows:
                exception(row, "CONFLICTING_ID")
            continue
        for row in duplicates:
            exception(row, "DUPLICATE")
        amount = money(payment["amount"])
        total = totals[payment["currency"]]
        total["gross_receipts"] += max(amount, ZERO)
        total["refunds"] += max(-amount, ZERO)
        total["net_receipts"] += amount
        invoice_id = payment["invoice_id"]
        invoice = lookup.get(invoice_id)
        if not invoice_id:
            total["unallocated"] += amount
            exception(payment, "UNALLOCATED")
            continue
        if invoice is None:
            code = "UNKNOWN_INVOICE"
        elif invoice["status"] != "ACTIVE":
            code = "CANCELLED_INVOICE"
        elif invoice["customer"] != payment["customer"]:
            code = "CUSTOMER_MISMATCH"
        elif invoice["currency"] != payment["currency"]:
            code = "CURRENCY_MISMATCH"
        else:
            matched[invoice_id].append(payment)
            continue
        total["unmatched"] += amount
        exception(payment, code)

    for invoice_id, invoice in lookup.items():
        amounts = dict.fromkeys(INVOICE_METRICS, ZERO)
        if invoice["status"] == "ACTIVE":
            billed = money(invoice["amount"])
            current = ZERO
            crossing = None
            for payment in sorted(matched[invoice_id], key=lambda row: row["date"]):
                previous = current
                current += money(payment["amount"])
                if previous <= billed < current:
                    crossing = payment
            applied = min(billed, max(current, ZERO))
            receivable = billed - applied
            overdue = receivable if date.fromisoformat(invoice["due_date"]) < cutoff else ZERO
            overpayment = max(current - billed, ZERO)
            if overpayment:
                exception(crossing, "OVERPAYMENT")
            amounts.update(matched_net=current, applied=applied, receivable=receivable,
                           overdue=overdue, overpayment=overpayment)
            total = totals[invoice["currency"]]
            total["active_invoices"] += billed
            total["applied"] += applied
            total["receivables"] += receivable
            total["overdue"] += overdue
            total["overpayments"] += overpayment
            account = customers[invoice["customer"]].setdefault(
                invoice["currency"], {"receivables": ZERO, "overdue": ZERO}
            )
            account["receivables"] += receivable
            account["overdue"] += overdue
        out[invoice_id] = {**invoice, "amount": money(invoice["amount"]), **amounts}
    return out, exceptions, {"as_of": as_of, "currencies": dict(totals), "customers": dict(customers)}


def compare_map(actual, expected, label, failures):
    if not isinstance(actual, dict) or actual.keys() != expected.keys():
        failures.append(f"{label}: неверный набор полей или объектов.")
        return
    for key, value in expected.items():
        got = actual[key]
        if isinstance(value, dict):
            compare_map(got, value, f"{label}/{key}", failures)
        else:
            try:
                same = money(got) == value if isinstance(value, Decimal) else got == value
            except (InvalidOperation, ValueError):
                same = False
            if not same:
                failures.append(f"{label}/{key}: ожидается {value}, получено {str(got)[:80]}.")


def check_outputs(files, case):
    invoices = read_csv(case["invoices"], INVOICE_FIELDS)
    payments = read_csv(case["payments"], PAYMENT_FIELDS)
    target_invoices, target_exceptions, target_summary = oracle(invoices, payments, case["as_of"])
    failures = []
    required = INVOICE_FIELDS + INVOICE_METRICS
    rows = read_csv(files["reconciliation.csv"], required)
    by_id = {row["invoice_id"]: {key: row[key] for key in required} for row in rows}
    if len(by_id) != len(rows):
        failures.append("В reconciliation.csv есть повторные счета.")
    compare_map(by_id, target_invoices, "reconciliation.csv", failures)
    discrepancy_rows = read_csv(files["exceptions.csv"], ("payment_id", "invoice_id", "code", "action"))
    discrepancy = Counter((row["payment_id"], row["invoice_id"], row["code"]) for row in discrepancy_rows)
    for item, count in (target_exceptions - discrepancy).items():
        failures.append(f"exceptions.csv: отсутствует {item} × {count}.")
    for item, count in (discrepancy - target_exceptions).items():
        failures.append(f"exceptions.csv: лишняя классификация {item} × {count}.")
    if any(not row["action"].strip() for row in discrepancy_rows):
        failures.append("Во всех строках exceptions.csv требуется указать действие.")
    summary = json.loads(files["summary.json"], parse_float=Decimal, parse_int=Decimal,
                         object_pairs_hook=unique_object)
    compare_map(summary, target_summary, "summary.json", failures)
    return failures[:20]


def run_broker(payload):
    command = "/usr/bin/python3 -I -S -c " + shlex.quote(REMOTE_BROKER)
    env = None
    if os.name == "nt" and not os.environ.get("ProgramData"):
        import winreg

        folders = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, folders) as registry:
            program_data, _ = winreg.QueryValueEx(registry, "Common AppData")
        env = {**os.environ, "ProgramData": program_data}
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=yes",
         "-o", "ClearAllForwardings=yes", "-T", HOST, command],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"), capture_output=True, timeout=57,
        check=False, env=env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0 or len(result.stdout) > MAX_RESULT:
        raise RuntimeError(f"Изолированный проверяющий процесс завершился с кодом {result.returncode}.")
    return json.loads(result.stdout)


def verify_reconciliation(staged_content: str, expected_sha256: str, command_args: list[str]) -> dict:
    """Проверить шесть исходных файлов перед публикацией и вернуть три реально созданных файла.

    Для файлов, уже записанных в открытом проекте, используй verify_workspace_reconciliation.

    staged_content — JSON map ровно из invoices.csv, payments.csv, reconcile.py,
    test_reconcile.py, report.md, README.md. Значения — полный текст файлов.
    expected_sha256 — SHA-256 точного staged_content в UTF-8.
    command_args — аргументы по умолчанию для python3 reconcile.py: ["--invoices","{invoices}",
    "--payments","{payments}","--as-of","{as_of}","--output-dir","{output_dir}"].
    Согласованный план может переопределить флаги. Каждый плейсхолдер должен
    встречаться ровно один раз отдельным аргументом.
    Запиши три именованных файла напрямую в {output_dir}. Исходные файлы только для чтения.

    summary.json ровно {as_of,currencies,customers}. currencies[currency] содержит
    active_invoices,gross_receipts,refunds (положительная величина),net_receipts,applied,
    receivables,overdue,overpayments,unallocated (без счёта),unmatched (остальные незачтённые).
    customers[customer][currency] содержит receivables и overdue для всех активных счетов,
    включая нулевые остатки. Суммы — точные десятичные числа или строки.
    reconciliation.csv содержит invoice_id,customer,currency,amount,due_date,status,
    matched_net,applied,receivable,overdue,overpayment для всех счетов, включая отменённые
    (у отменённых нулевые расчётные поля). matched_net включает возвраты со знаком.
    overdue — сумма просроченного остатка. Платёж по отменённому счёту входит в unmatched.

    exceptions.csv содержит payment_id,invoice_id,code,action. Используй коды DUPLICATE
    (одна строка на каждое отброшенное повторение), CONFLICTING_ID (на каждую запись конфликта),
    UNALLOCATED, UNKNOWN_INVOICE, CANCELLED_INVOICE, CUSTOMER_MISMATCH, CURRENCY_MISMATCH,
    AFTER_CUTOFF, INVALID_DATE, INVALID_AMOUNT, MISSING_FIELD и OVERPAYMENT (на платёж,
    после которого итоговый нетто-платёж по счёту превысил сумму счёта).
    Проверяй дату платежа и границу периода до проверки остальных полей. Пустые payment_id,
    customer, currency или amount в операции внутри периода означают MISSING_FIELD.
    Такую операцию исключи из всех итогов. Пустой invoice_id означает UNALLOCATED.
    Просрочка учитывается строго после due_date. Реальный CLI и unittest запускаются
    без сети. Финансовые суммы и список исключений проверяются независимым расчётом.
    """
    checks = []

    def finish(stage, failures):
        checks.append({"stage": stage, "failures": failures})
        return {"status": "fail", "sha256": expected_sha256, "checks": checks}

    try:
        data = staged_content.encode("utf-8")
        if not 0 < len(data) <= MAX_PAYLOAD or sha256(data).hexdigest() != expected_sha256:
            raise ValueError("Размер исходного пакета или SHA-256 не совпадает.")
        sources = json.loads(staged_content, object_pairs_hook=unique_object)
        if not isinstance(sources, dict) or sources.keys() != SOURCES or not all(
            isinstance(value, str) and value.strip() for value in sources.values()
        ):
            raise ValueError("Ожидался точный набор из шести непустых исходных файлов.")
        placeholders = Counter(arg for arg in command_args if arg in PLACEHOLDERS)
        if len(command_args) > 16 or placeholders != dict.fromkeys(PLACEHOLDERS, 1) or any(
            arg not in PLACEHOLDERS and not re.fullmatch(r"--?[A-Za-z][A-Za-z0-9_-]{0,50}", arg)
            for arg in command_args
        ):
            raise ValueError("Укажи четыре одиночных плейсхолдера, при необходимости с флагами CLI.")
        original = re.findall(
            r"^```csv[ \t]*\n(.*?)^```[ \t]*$", BRIEF.read_text(encoding="utf-8-sig"), re.M | re.S
        )
        if len(original) != 2:
            raise ValueError("Утверждённое ТЗ должно содержать два CSV.")
        invoices = read_csv(sources["invoices.csv"], INVOICE_FIELDS)
        payments = read_csv(sources["payments.csv"], PAYMENT_FIELDS)
        differences = [*input_differences("invoices.csv", invoices, read_csv(original[0], INVOICE_FIELDS)),
                       *input_differences("payments.csv", payments, read_csv(original[1], PAYMENT_FIELDS))]
        if differences:
            return finish("inputs", differences)
        baseline = {"as_of": ORIGINAL_DATE, "invoices": sources["invoices.csv"], "payments": sources["payments.csv"]}
        changed = changed_case(invoices, payments)
    except (OSError, ValueError, TypeError, csv.Error, RecursionError) as error:
        return finish("inputs", [str(error)])
    checks.append({"stage": "inputs", "failures": [], "invoices": len(invoices), "payments": len(payments)})

    try:
        result = run_broker({"program": sources["reconcile.py"], "tests": sources["test_reconcile.py"],
                             "cases": {"baseline": baseline, "repeat": baseline, "changed": changed},
                             "args": command_args})
        if "failed" in result:
            return finish("execution", [f"{result['failed']}: {result.get('details', '')}"])
        if result["baseline"] != result["repeat"]:
            return finish("execution", ["Повтор исходного запуска создал другие выходные файлы."])
        checks.append({"stage": "execution", "failures": [], "tests": result["test_count"],
                       "cases": ["baseline", "repeat", "changed"], "isolator": "bwrap"})
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        return finish("execution", [str(error)])

    failures = []
    for name, case in (("baseline", baseline), ("changed", changed)):
        try:
            failures.extend(f"{name}: {failure}" for failure in check_outputs(result[name], case))
        except (KeyError, ValueError, TypeError, csv.Error, InvalidOperation, RecursionError) as error:
            failures.append(f"{name}: {error}")
    if failures:
        return finish("oracle", failures)
    checks.append({"stage": "oracle", "failures": [], "cases": ["baseline", "changed"]})
    return {"status": "pass", "sha256": expected_sha256, "checks": checks,
            "generated_files": result["baseline"]}


def verify_workspace_reconciliation(workspace_path: str, command_args: list[str] | None = None) -> dict:
    """Проверить сохранённые файлы сверки. Передай только путь открытого проекта.

    Инструмент читает шесть исходных файлов из папки настроенного ТЗ, вычисляет их SHA-256,
    запускает программу и тесты в изоляции и возвращает отчёт с фактическими результатами.
    Передавай command_args, только если программа использует другой CLI.
    """
    try:
        workspace = Path(workspace_path)
        if not workspace.is_absolute() or workspace.resolve(strict=True) != BRIEF.resolve(strict=True).parent:
            raise ValueError("Укажи открытую папку, содержащую настроенное исходное ТЗ.")
        workspace = workspace.resolve(strict=True)
        staged = {}
        total_bytes = 0
        for name in sorted(SOURCES):
            path = workspace / name
            if path.resolve(strict=True) != path or not path.is_file():
                raise ValueError(f"Ожидался обычный файл проекта {name}.")
            with path.open("rb") as stream:
                data = stream.read(MAX_PAYLOAD - total_bytes + 1)
            total_bytes += len(data)
            if total_bytes > MAX_PAYLOAD:
                raise ValueError("Файлы превышают допустимый размер пакета.")
            staged[name] = data.decode("utf-8")
        serialized = json.dumps(staged, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = sha256(serialized.encode("utf-8")).hexdigest()
    except OSError as error:
        return {"status":"fail", "checks":[{"stage":"inputs", "failures":[
            f"Не удалось прочитать файлы проекта: {Path(error.filename).name if error.filename else str(error)}."]}]}
    except ValueError as error:
        return {"status":"fail", "checks":[{"stage":"inputs", "failures":[str(error)]}]}
    args = list(DEFAULT_COMMAND_ARGS) if command_args is None else command_args
    return verify_reconciliation(serialized, digest, args)


def main():
    global BRIEF, HOST
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--ssh-target", required=True, help="Destination as host or user@host")
    args = parser.parse_args()
    if not re.fullmatch(r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*@)?[A-Za-z0-9][A-Za-z0-9.-]*", args.ssh_target):
        parser.error("--ssh-target must be a DNS name or IPv4 address, optionally prefixed with user@")
    BRIEF = args.brief.resolve()
    if not BRIEF.is_file():
        parser.error("--brief must identify an existing benchmark prompt")
    HOST = args.ssh_target

    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Financial reconciliation check")
    server.tool()(verify_reconciliation)
    server.tool()(verify_workspace_reconciliation)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
