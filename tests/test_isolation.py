"""The oracle must stay hidden from the agent and the loop.

This checks imports. The canary-string test in Phase 4.2 checks the other route: that no
oracle output or test-split trace ever appears in a proposer prompt.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "harness"
FORBIDDEN = "harness.oracle"
SEALED_PACKAGES = ["agent", "loop"]


def imported_modules(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return found


def test_agent_and_loop_never_import_the_oracle():
    offenders = []
    for package in SEALED_PACKAGES:
        for path in (SRC / package).rglob("*.py"):
            if any(m == FORBIDDEN or m.startswith(FORBIDDEN + ".") for m in imported_modules(path)):
                offenders.append(str(path.relative_to(SRC)))
    assert not offenders, f"these files import the hidden oracle: {offenders}"


def test_the_check_itself_detects_an_oracle_import(tmp_path):
    sample = tmp_path / "bad.py"
    sample.write_text("from harness.oracle import goals\nfrom harness import oracle\n")
    modules = imported_modules(sample)
    assert "harness.oracle" in modules
