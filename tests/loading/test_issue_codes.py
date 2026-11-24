"""LOAD-6 / TAB-3: every emitted issue code is registered, documented and addressed."""

import ast
import re
from pathlib import Path
from typing import get_args

from embed_data_graph.sources.embed.issue_codes import ISSUE_SEVERITY, IssueCode

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = sorted((ROOT / "src/embed_data_graph/sources/embed").glob("*.py")) + [ROOT / "src/embed_data_graph/core/tables.py"]
# Callables whose first argument or ``code=`` keyword is an issue code, directly or after forwarding.
EMITTERS = {"issue", "registered", "_issue", "TableIssue", "TableNormalizationError", "MagViewNormalizationWarning"}
# f-string families, expanded over every value the adapter passes.
FAMILIES = {
    "missing_{grain}_identity": ["patient", "body_measurement", "exam", "finding", "medication_history",
                                 "reported_procedure_history", "cancer_history"],
    "unknown_{kind}_history_category": ["medication", "procedure"],
    "unknown_{kind}_history_code": ["medication", "procedure"],
    "conflicting_{axis_name}": ["ml", "si", "depth"],
}


def test_literal_type_and_registry_agree():
    assert set(get_args(IssueCode)) == set(ISSUE_SEVERITY)


def _emitted():
    literals, templates = set(), set()
    for path in ADAPTER:
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            if name == "keep_unresolved" and len(node.args) > 3 and isinstance(node.args[3], ast.Constant):
                literals.add(node.args[3].value)
            if name not in EMITTERS:
                continue
            argument = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "code"), None)
            if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                literals.add(argument.value)
            elif isinstance(argument, ast.JoinedStr):
                templates.add(ast.unparse(argument)[2:-1])
    return literals, templates


def test_every_code_the_adapter_emits_is_registered():
    literals, templates = _emitted()
    assert templates == set(FAMILIES), "a new f-string code family needs its expansion listed here"
    expanded = {template.replace(template[template.index("{"):template.index("}") + 1], value)
                for template, values in FAMILIES.items() for value in values}
    unregistered = (literals | expanded) - set(ISSUE_SEVERITY)
    assert not unregistered


def test_docs_table_lists_the_registry():
    api = (ROOT / "docs/api.md").read_text()
    section = api.split("### Issue codes", 1)[1].split("\n## ", 1)[0]
    rows = dict(re.findall(r"^\| `([a-z_]+)` \| (error|warning|info) \|", section, re.M))
    assert rows == {code: severity.value for code, severity in ISSUE_SEVERITY.items()}
