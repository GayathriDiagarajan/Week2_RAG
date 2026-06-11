"""
prep_knowledge_base.py
----------------------
Turns your raw source files into a clean `knowledge_base/` folder that n8n can
ingest into Pinecone. Each historic test case becomes ONE markdown file, so RAG
retrieves whole, coherent test cases (not random half-rows).

Sources (in this folder):
  - Salesforce_testrepository.xlsx   -> one file per test case (TC 1, TC 2, ...)
  - Create a Lead_Repository.xlsx    -> test data + element locators
  - Lead Creation_User Story.docx    -> the requirement / acceptance criteria
  - Create a Lead_FF.docx            -> the Gherkin functional flow

Run:
  uv run python prep_knowledge_base.py
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from openpyxl import load_workbook

ROOT = Path(__file__).parent
OUT = ROOT / "knowledge_base"

REPO_XLSX = ROOT / "Salesforce_testrepository.xlsx"
DATA_XLSX = ROOT / "Create a Lead_Repository.xlsx"
STORY_DOCX = ROOT / "Lead Creation_User Story.docx"
FLOW_DOCX = ROOT / "Create a Lead_FF.docx"

# A second, different-domain repository (Zurich insurance) for corpus diversity.
# Lives in the sibling "Docs" folder, not the project folder.
BPTR_XLSX = ROOT.parent / "Docs" / "BPTR Framework_Commercial Property Owners.xlsx"
TC_ID_RE = re.compile(r"_TC_\d+")


def slugify(text: str, maxlen: int = 60) -> str:
    text = re.sub(r"[^\w\s-]", "", text or "").strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:maxlen].strip("-") or "untitled"


def write(path: Path, content: str) -> None:
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    print(f"  wrote {path.relative_to(ROOT)}")


def cell(value) -> str:
    return "" if value is None else str(value).strip()


# ---------------------------------------------------------------------------
# 1. Historic test cases -> one markdown doc per test case
# ---------------------------------------------------------------------------
def export_test_cases() -> int:
    wb = load_workbook(REPO_XLSX, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    # Header: Requirement ID | test_case_id | test_scenario | Test Step |
    #         Expected Result | module | Domain
    cases: list[dict] = []
    current: dict | None = None
    for row in rows[1:]:
        row = list(row) + [None] * (7 - len(row))
        req, tcid, scenario, step, expected, module, domain = (cell(x) for x in row[:7])
        if tcid:  # a non-empty test_case_id starts a new test case
            current = {
                "req": req,
                "id": tcid,
                "scenario": scenario,
                "module": module,
                "domain": domain,
                "steps": [],
            }
            cases.append(current)
        if current is not None and (step or expected):
            current["steps"].append((step, expected))

    count = 0
    for c in cases:
        if not c["steps"]:
            continue
        count += 1
        title = c["scenario"] or c["id"]
        lines = [
            f"# {c['id']}: {title}",
            "",
            f"- **Requirement ID:** {c['req']}",
            f"- **Test Case ID:** {c['id']}",
            f"- **Module:** {c['module']}",
            f"- **Domain:** {c['domain']}",
            f"- **Scenario:** {title}",
            "",
            "## Steps",
            "",
            "| # | Test Step | Expected Result |",
            "| - | --------- | --------------- |",
        ]
        for i, (step, expected) in enumerate(c["steps"], 1):
            s = step.replace("|", "\\|")
            e = expected.replace("|", "\\|")
            lines.append(f"| {i} | {s} | {e} |")
        fname = f"testcase_{slugify(c['id'])}_{slugify(title)}.md"
        write(OUT / fname, "\n".join(lines))
    return count


# ---------------------------------------------------------------------------
# 2. Test data + locators
# ---------------------------------------------------------------------------
def export_repository_data() -> None:
    wb = load_workbook(DATA_XLSX, read_only=True, data_only=True)

    def sheet_pairs(ws) -> list[tuple[str, str]]:
        out = []
        for row in ws.iter_rows(values_only=True):
            row = list(row) + [None, None]
            k, v = cell(row[0]), cell(row[1])
            if k and k.lower() != "fieldname":
                out.append((k, v))
        return out

    sheets = wb.sheetnames
    data = sheet_pairs(wb[sheets[0]]) if len(sheets) > 0 else []
    locators = sheet_pairs(wb[sheets[1]]) if len(sheets) > 1 else []
    wb.close()

    lines = ["# Lead Creation - Test Data", "", "| Field | Value |", "| ----- | ----- |"]
    for k, v in data:
        lines.append(f"| {k} | {v} |")
    write(OUT / "reference_test_data.md", "\n".join(lines))

    lines = ["# Lead Creation - Element Locators", "", "| Element | Locator (xpath) |", "| ------- | --------------- |"]
    for k, v in locators:
        lines.append(f"| {k} | `{v}` |")
    write(OUT / "reference_locators.md", "\n".join(lines))


# ---------------------------------------------------------------------------
# 3. Requirement docs
# ---------------------------------------------------------------------------
def docx_text(path: Path) -> str:
    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n\n".join(parts)


def export_docs() -> None:
    if STORY_DOCX.exists():
        write(OUT / "requirement_user_story.md", "# Lead Creation - User Story\n\n" + docx_text(STORY_DOCX))
    if FLOW_DOCX.exists():
        write(OUT / "requirement_functional_flow.md", "# Lead Creation - Functional Flow\n\n" + docx_text(FLOW_DOCX))


# ---------------------------------------------------------------------------
# 4. Second domain — Zurich BPTR "Generic Test Cases" sheet
# ---------------------------------------------------------------------------
def export_bptr() -> int:
    if not BPTR_XLSX.exists():
        print(f"  (BPTR file not found at {BPTR_XLSX}, skipping second domain)")
        return 0
    wb = load_workbook(BPTR_XLSX, read_only=True, data_only=True)
    if "Generic Test Cases" not in wb.sheetnames:
        wb.close()
        return 0
    ws = wb["Generic Test Cases"]
    rows = []
    for row in ws.iter_rows(values_only=True):
        row = list(row) + [None] * 6
        b, c, d, e = (cell(row[1]), cell(row[2]), cell(row[3]), cell(row[4]))
        if b or c or d or e:
            rows.append((b, c, d, e))
    wb.close()

    cases: list[dict] = []
    cur: dict | None = None
    for b, c, d, e in rows:
        if TC_ID_RE.search(b):  # e.g. UR_FQ_CPO_TC_01 -> starts a new test case
            cur = {"id": b, "scenario": c, "objective": "", "pre": "", "post": "", "steps": []}
            cases.append(cur)
            continue
        if cur is None:
            continue
        label = b.lower()
        if label == "test objective":
            cur["objective"] = c
        elif label == "pre condition":
            cur["pre"] = c
        elif label == "post condition":
            cur["post"] = c
        elif label == "s no":
            continue  # the "Test Steps | Expected Result | Test Data" header
        elif b.isdigit():
            cur["steps"].append((c, d, e))

    count = 0
    for tc in cases:
        if not tc["steps"]:
            continue
        count += 1
        lines = [
            f"# {tc['id']}: {tc['scenario']}",
            "",
            f"- **Test Case ID:** {tc['id']}",
            "- **Module:** Commercial Property Owners",
            "- **Domain:** Insurance (Zurich)",
            f"- **Objective:** {tc['objective']}",
            f"- **Pre-condition:** {tc['pre']}",
            f"- **Post-condition:** {tc['post']}",
            "",
            "## Steps",
            "",
            "| # | Test Step | Expected Result | Test Data |",
            "| - | --------- | --------------- | --------- |",
        ]
        for i, (step, expected, td) in enumerate(tc["steps"], 1):
            s = step.replace("|", "\\|")
            ex = expected.replace("|", "\\|")
            t = td.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {i} | {s} | {ex} | {t} |")
        fname = f"testcase_{slugify(tc['id'])}_{slugify(tc['scenario'])}.md"
        write(OUT / fname, "\n".join(lines))
    return count


def main() -> None:
    # Clear existing .md files rather than removing the folder
    # (OneDrive often locks the directory handle, which breaks rmtree on Windows).
    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.glob("*.md"):
        try:
            stale.unlink()
        except OSError:
            pass
    print(f"Building knowledge base in {OUT.relative_to(ROOT)}/ ...")
    n = export_test_cases()
    export_repository_data()
    export_docs()
    n2 = export_bptr()
    total = len(list(OUT.glob("*.md")))
    print(f"\nDone. {n} Salesforce + {n2} Insurance test-case docs + reference docs = {total} files total.")
    print("Next: point n8n's 'Read Files from Disk' node at this folder and run the ingest workflow.")


if __name__ == "__main__":
    main()
