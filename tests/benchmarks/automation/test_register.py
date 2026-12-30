"""The capability register keeps every item of the research, with a status and an owner (WP-5.00)."""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[3] / "docs"


def test_every_finding_and_gap_has_a_status_and_a_work_package():
    register = (DOCS / "research/automation/capability-register.md").read_text(encoding="utf-8")
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in register.splitlines() if re.match(r"\| A[FG]\d", line)]
    dossier = (DOCS / "research/automation/plc-products.md").read_text(encoding="utf-8")
    items = re.findall(r"^\| (AF\d+|AG\d+)\b", dossier, re.MULTILINE)
    assert len(items) == 21 and [row[0] for row in rows] == items
    planned = set(re.findall(r"^\| (5\.\d\d) \|", (DOCS / "plan/PHASE-5-AUTOMATION.md").read_text(encoding="utf-8"), re.MULTILINE))
    for item, _, status, evidence, owners in rows:
        assert status in {"supported", "limited", "missing", "deferred"} and len(evidence) > 20, item
        assert owners and set(owners.split(", ")) <= planned, item
