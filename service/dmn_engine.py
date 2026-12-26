from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from service.schemas import DMNDecision, DMNInput

DMN_NS = {"dmn": "https://www.omg.org/spec/DMN/20191111/MODEL/"}
DEFAULT_DMN_PATH = Path(__file__).resolve().parent.parent / "rules" / "escalation_policy.dmn"


@dataclass(frozen=True)
class _ParsedRule:
    rule_id: str
    priority: int
    description: str
    input_entries: list[str]
    output_value: str


def _matches_feel_unary(value: Any, expr: str) -> bool:
    raw = expr.strip()
    if raw == "" or raw == "-":
        return True

    if isinstance(value, bool):
        low = raw.lower()
        if low == "true":
            return value is True
        if low == "false":
            return value is False
        return False

    if isinstance(value, str):
        target = raw.strip('"').strip("'")
        return value == target

    if isinstance(value, (int, float)):
        for op, fn in (
            ("<=", lambda a, b: a <= b),
            (">=", lambda a, b: a >= b),
            ("<", lambda a, b: a < b),
            (">", lambda a, b: a > b),
            ("=", lambda a, b: a == b),
        ):
            if raw.startswith(op):
                threshold = float(raw[len(op):].strip())
                return fn(float(value), threshold)
        return float(value) == float(raw)

    return False


class DMNEscalationEngine:
    """Deterministic DMN 1.3 evaluator (Hit Policy: FIRST) backed directly by escalation_policy.dmn."""

    def __init__(self, dmn_path: Path | str = DEFAULT_DMN_PATH) -> None:
        self.dmn_path = Path(dmn_path)
        if not self.dmn_path.exists():
            raise FileNotFoundError(f"DMN policy file not found: {self.dmn_path}")
        self.input_names, self.hit_policy, self.rules = self._load_table(self.dmn_path)
        if self.hit_policy != "FIRST":
            raise ValueError(f"Expected DMN hitPolicy='FIRST', got '{self.hit_policy}'")

    @staticmethod
    def _load_table(path: Path) -> tuple[list[str], str, list[_ParsedRule]]:
        tree = ET.parse(path)
        root = tree.getroot()
        table = root.find(".//dmn:decisionTable", DMN_NS)
        if table is None:
            raise ValueError(f"No <decisionTable> found in {path}")

        hit_policy = table.attrib.get("hitPolicy", "FIRST").upper()
        input_names = [
            inp.attrib["label"]
            for inp in table.findall("dmn:input", DMN_NS)
        ]

        parsed_rules: list[_ParsedRule] = []
        for idx, rule_el in enumerate(table.findall("dmn:rule", DMN_NS), start=1):
            rule_id = rule_el.attrib.get("id", f"Rule_{idx}")
            desc_el = rule_el.find("dmn:description", DMN_NS)
            description = (desc_el.text or "").strip() if desc_el is not None else ""
            entries = [
                (ie.findtext("dmn:text", default="", namespaces=DMN_NS) or "").strip()
                for ie in rule_el.findall("dmn:inputEntry", DMN_NS)
            ]
            if len(entries) != len(input_names):
                raise ValueError(
                    f"Rule '{rule_id}' has {len(entries)} inputEntry elements, expected {len(input_names)}."
                )
            out_el = rule_el.find("dmn:outputEntry/dmn:text", DMN_NS)
            out_text = (out_el.text or "").strip().strip('"').strip("'") if out_el is not None else ""
            parsed_rules.append(
                _ParsedRule(
                    rule_id=rule_id,
                    priority=idx,
                    description=description,
                    input_entries=entries,
                    output_value=out_text,
                )
            )

        return input_names, hit_policy, parsed_rules

    def evaluate(self, dmn_input: DMNInput) -> DMNDecision:
        data = dmn_input.model_dump()
        for rule in self.rules:
            if all(
                _matches_feel_unary(data[name], expr)
                for name, expr in zip(self.input_names, rule.input_entries)
            ):
                return DMNDecision(
                    decisionOutcome=rule.output_value,  # type: ignore[arg-type]
                    matchedRuleId=rule.rule_id,
                    priority=rule.priority,
                    rationale=rule.description or f"Matched DMN rule {rule.rule_id}.",
                )

        # Fail-closed guard for uncovered Advisory conflict combinations (e.g. confidence < 0.85 or evidenceCount == 0).
        return DMNDecision(
            decisionOutcome="HUMAN_REVIEW_REQUIRED",
            matchedRuleId="FALLBACK_FAIL_CLOSED",
            priority=len(self.rules) + 1,
            rationale="No explicit DMN rule matched; failed closed to HUMAN_REVIEW_REQUIRED.",
        )