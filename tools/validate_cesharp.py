"""Validate the CeSHarP (ICH M11) structured content of a protocol .docx.

Imports the docx into CDISC USDM v4 with usdm4_protocol's M11 importer, then runs the usdm4 rule
library (open source, data4knowledge) on the USDM JSON. Importer problems (content that could not
be mapped to a USDM element) are reported as findings too.
Needs Python 3.12 and the root requirements.txt.

Usage: python tools/validate_cesharp.py <file.docx> [--json out.json]

Exit code: 0 valid, 1 error-level findings, 2 could not run, 3 incomplete (no errors, but a rule
crashed or is not implemented, so the document was not fully checked).
"""

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

SUCCESS = "Success"
FAILURE = "Failure"
IMPORT_RULE_ID = "CESHARP_IMPORT"
ERROR_LEVELS = {"error", "exception", "critical"}

SEVERITY_ORDER = ("error", "warning", "info", "debug")
EXIT_CODES = {"VALID": 0, "INVALID": 1, "INCOMPLETE": 3}
EXIT_NOT_RUN = 2


class ValidatorFailed(RuntimeError):
    """The validator could not read the document, so no rule result means anything."""


@dataclass(frozen=True)
class Finding:
    severity: str
    section: str
    element: str
    message: str

    @property
    def location(self) -> str:
        return " / ".join(part for part in (self.section, self.element) if part)


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    status: str
    findings: tuple[Finding, ...] = ()
    reason: str = ""
    """Why a rule did not run (status "Exception" or "Not Implemented")."""

    @property
    def ran(self) -> bool:
        return self.status in (SUCCESS, FAILURE)


@dataclass(frozen=True)
class Validation:
    rules: tuple[RuleResult, ...]

    @property
    def findings(self) -> list[tuple[str, Finding]]:
        return [(rule.rule_id, finding) for rule in self.rules for finding in rule.findings]

    @property
    def not_run(self) -> list[RuleResult]:
        return [rule for rule in self.rules if not rule.ran]

    @property
    def verdict(self) -> str:
        if any(finding.severity == "error" for _, finding in self.findings):
            return "INVALID"
        if self.not_run:
            return "INCOMPLETE"
        return "VALID"

    def to_json(self) -> str:
        return json.dumps({"verdict": self.verdict, "rules": [asdict(rule) for rule in self.rules]}, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Validation":
        rules = []
        for rule in json.loads(text)["rules"]:
            findings = tuple(Finding(**finding) for finding in rule["findings"])
            rules.append(RuleResult(rule["rule_id"], rule["status"], findings, rule["reason"]))
        return cls(tuple(rules))


def severity_of(level: str) -> str:
    level = level.lower()
    return "error" if level in ERROR_LEVELS else level


def finding_from(row: dict) -> Finding:
    location = row.get("location") or {}
    element = ".".join(part for part in (location.get("klass"), location.get("attribute")) if part)
    return Finding(
        severity=severity_of(row["level"]),
        section=(location.get("path") or location.get("section") or "").strip(),
        element=element or (location.get("element") or "").strip(),
        message=row["message"],
    )


def rule_results(outcomes: dict) -> list[RuleResult]:
    """One RuleResult per rule outcome, ordered by rule id."""
    from simple_error_log import Errors

    rules = []
    for rule_id, outcome in sorted(outcomes.items()):
        findings = tuple(finding_from(row) for row in outcome.errors.to_dict(level=Errors.DEBUG))
        reason = (outcome.exception or "").strip().splitlines()
        rules.append(RuleResult(rule_id, outcome.status.value, findings, reason[0] if reason else ""))
    return rules


def validate(docx: Path) -> Validation:
    """Import docx to USDM, then run the usdm4 rule library on the result.

    The rule library reads its YAML files with the platform encoding, and on Windows (cp1252)
    most rules crash on that. Outside UTF-8 mode this runs the check in a UTF-8 child process.
    """
    if not sys.flags.utf8_mode:
        return validate_in_utf8_process(docx)

    from simple_error_log.errors import Errors
    from usdm4 import USDM4
    from usdm4_protocol import USDM4M11

    with tempfile.TemporaryDirectory() as work_dir:
        importer = USDM4M11()
        wrapper = importer.from_docx(str(docx), work_dir=work_dir)
        if wrapper is None:
            raise ValidatorFailed(f"The M11 importer could not read {docx.name}.\n{importer.errors.dump().strip()}")
        usdm_path = Path(work_dir) / "usdm.json"
        usdm_path.write_text(wrapper.model_dump_json(), encoding="utf-8")
        results = USDM4().validate(str(usdm_path))

    import_findings = tuple(finding_from(row) for row in importer.errors.to_dict(level=Errors.DEBUG))
    rules = [RuleResult(IMPORT_RULE_ID, FAILURE if import_findings else SUCCESS, import_findings)]
    rules += rule_results(results.outcomes)
    return Validation(tuple(rules))


def validate_in_utf8_process(docx: Path) -> Validation:
    """Run this script on docx in UTF-8 mode and read back its JSON."""
    with tempfile.TemporaryDirectory() as out_dir:
        json_path = Path(out_dir) / "validation.json"
        command = [sys.executable, "-X", "utf8", str(Path(__file__)), str(docx), "--json", str(json_path)]
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        if not json_path.is_file():
            raise ValidatorFailed(completed.stderr.strip() or f"validator exited with code {completed.returncode}")
        return Validation.from_json(json_path.read_text(encoding="utf-8"))


def format_report(name: str, validation: Validation) -> str:
    findings = sorted(validation.findings, key=lambda item: (SEVERITY_ORDER.index(item[1].severity), item[0]))
    counts = {severity: sum(finding.severity == severity for _, finding in findings) for severity in SEVERITY_ORDER}
    lines = [
        f"File:          {name}",
        f"Rules:         {len(validation.rules)} ({len(validation.not_run)} did not run)",
        f"Findings:      {len(findings)} (errors={counts['error']}, warnings={counts['warning']}, info={counts['info']})",
    ]
    for rule_id, finding in findings:
        lines.append(f"  [{finding.severity.upper():7}] {rule_id}  {finding.location}")
        lines.append(f"            {finding.message}")
    for rule in validation.not_run:
        lines.append(f"  [NOT RUN] {rule.rule_id} {rule.status}: {rule.reason}")
    lines.append(f"RESULT: {validation.verdict}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the CeSHarP (M11) structure of a protocol .docx")
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", type=Path, help="also write the per-rule results to this JSON file")
    args = parser.parse_args()

    if args.file.suffix.lower() != ".docx" or not args.file.is_file():
        print(f"Not a .docx file: {args.file}", file=sys.stderr)
        return EXIT_NOT_RUN
    try:
        validation = validate(args.file)
    except ValidatorFailed as error:
        print(error, file=sys.stderr)
        return EXIT_NOT_RUN

    print(format_report(args.file.name, validation))
    if args.json:
        args.json.write_text(validation.to_json(), encoding="utf-8")
    return EXIT_CODES[validation.verdict]


if __name__ == "__main__":
    sys.exit(main())
