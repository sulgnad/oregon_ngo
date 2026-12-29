"""Research-note extraction in ``scripts/build_county_report.py``.

The report quotes the all-caps notes researchers left in seed-file comments
(``STATUS:``, ``SERVICE CHANGE:`` ...). Quoting too little is worse than
quoting nothing: \"shelters were suspended\" without \"one reopened\" misleads.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_county_report.py"
_spec = importlib.util.spec_from_file_location("build_county_report", SCRIPT)
report = importlib.util.module_from_spec(_spec)
# The script defines a dataclass; on Python 3.9 dataclasses look their module
# up in sys.modules, so it has to be registered before it executes.
sys.modules[_spec.name] = report
_spec.loader.exec_module(report)


def _comments(text: str) -> list[str]:
    return [f"  # {line}" for line in text.strip("\n").splitlines()]


def test_note_runs_to_the_end_of_its_paragraph() -> None:
    lines = _comments(
        """
Sources: unityshelter.org.
SERVICE HISTORY: shelters were suspended in May
2025. One reopened in December 2025, restoring
50 beds.
Programme sites: elsewhere.
"""
    )
    assert report._marker_notes(lines) == [
        (
            "Service History",
            "shelters were suspended in May 2025. One reopened in December 2025, restoring 50 beds.",
        )
    ]


def test_a_line_ending_mid_sentence_does_not_end_the_note() -> None:
    lines = _comments(
        """
STATUS: OHSU was considering a conversion; staff wrote
to leadership opposing it;
OHSU said it remains committed. No conversion was announced.
org_type is recorded as government.
"""
    )
    [(marker, text)] = report._marker_notes(lines)
    assert marker == "Status"
    assert text.endswith("No conversion was announced.")
    assert "org_type" not in text


def test_marker_followed_by_a_comma() -> None:
    lines = _comments("CAUTION, not reflected in the export: audits are behind.")
    assert report._marker_notes(lines) == [("Caution", "not reflected in the export: audits are behind.")]


def test_mixed_case_text_is_not_a_marker() -> None:
    lines = _comments("OHSU said it was considering a change.\nURL fixed 2026-10-19: moved.")
    assert report._marker_notes(lines) == []


def test_a_new_marker_ends_the_previous_note() -> None:
    lines = _comments("MOVE: the office moved\nACROSS TOWN: unrelated")
    notes = report._marker_notes(lines)
    assert [m for m, _ in notes] == ["Move", "Across Town"]
    assert notes[0][1] == "the office moved"


def test_long_note_is_clipped_at_a_sentence_boundary() -> None:
    sentence = "This sentence is fifty characters long, near enough. "
    text = report._clip(sentence * 20, limit=120)
    # Cut after the last whole sentence that fits, then marked as truncated.
    assert text.endswith("near enough. …")
    assert len(text) <= 120 + len(" …")


def test_short_note_is_returned_whole() -> None:
    assert report._clip("Paused  in\nMarch.") == "Paused in March."


@pytest.fixture
def seeds_dir(tmp_path: Path, monkeypatch) -> Path:
    (tmp_path / "counties").mkdir()
    monkeypatch.setattr(report, "SEEDS_DIR", tmp_path)
    return tmp_path


def test_notes_attach_to_the_entry_that_follows_them(seeds_dir: Path) -> None:
    (seeds_dir / "counties" / "testshire.yml").write_text(
        """# File header.
#   - EXCLUDED: a header note must not attach to the first entry.

organizations:
  # Sources: own site.
  - name: "First Org"
    city: "Corvallis"

  # STATUS: paused in March, resumed in June.
  - name: "Second Org"
""",
        encoding="utf-8",
    )
    entries, notes = report._load_seeds("Testshire")
    assert set(entries) == {"First Org", "Second Org"}
    assert notes.get("First Org", []) == []
    assert notes["Second Org"] == [("Status", "paused in March, resumed in June.")]


# --- tribal split and Excel workbook (2026-12-27) ---------------------------


def _record(name: str, org_type: str, level: str = "") -> "report.Record":
    return report.Record(
        county="Coos",
        flat={"Org_Agency_Name": name, "Org_Agency_Level": level},
        org={"organization_id": name},
        loc={},
        payload={"org_type": org_type},
        sal=[],
        seed={},
    )


def test_tribal_programs_are_recognised_by_org_type() -> None:
    assert report.is_tribal(_record("Coquille Indian Housing Authority", "tribal_government"))
    assert not report.is_tribal(_record("Coos County Public Health", "government", "County"))
    assert not report.is_tribal(_record("ORCCA", "nonprofit", "City"))


def test_a_seeded_tribal_agency_level_also_counts() -> None:
    assert report.is_tribal(_record("Tribal clinic", "unknown", "Tribal"))


def test_split_keeps_order_and_separates_tribal() -> None:
    rows = [_record("A", "nonprofit"), _record("B", "tribal_government"), _record("C", "government")]
    main, tribal = report.split_tribal(rows)
    assert [r.name for r in main] == ["A", "C"]
    assert [r.name for r in tribal] == ["B"]


def test_workbook_has_the_example_sheets_in_order(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    tables = {
        "flat": (["Organization_ID", "Org_Agency_Name"], [{"Organization_ID": "x", "Org_Agency_Name": "Haven"}]),
        "locations": (["location_id"], [{"location_id": "l1"}]),
        "organizations": (["organization_id"], [{"organization_id": "x"}]),
        "service_at_location": (["service_at_location_id"], []),
        "services": (["service_id"], [{"service_id": "SRV_001"}]),
    }
    path = tmp_path / "pkg.xlsx"
    report.write_workbook(path, tables)
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == [
        "Map Database",
        "(Main) Location Table",
        "Organization Table",
        "Service at Location",
        "Service Table",
    ]
    ws = wb["Map Database"]
    assert [c.value for c in ws[1]] == ["Organization_ID", "Org_Agency_Name"]
    assert [c.value for c in ws[2]] == ["x", "Haven"]
    assert wb["Service at Location"].max_row == 1  # header only


def test_workbook_cells_stay_text(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    tables = {key: (["v"], [{"v": "00123"}, {"v": "=SUM(A1)"}]) for key in report.WORKBOOK_SHEETS.values()}
    path = tmp_path / "pkg.xlsx"
    report.write_workbook(path, tables)
    ws = openpyxl.load_workbook(path)["Service Table"]
    assert ws["A2"].value == "00123"
    assert ws["A3"].value == "=SUM(A1)" and ws["A3"].data_type == "s"


def test_flagged_rows_get_a_light_red_background(tmp_path: Path) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    tables = {key: (["v"], [{"v": "ok"}, {"v": "check me"}]) for key in report.WORKBOOK_SHEETS.values()}
    flags = {"flat": [False, True], "organizations": [False, True]}
    path = tmp_path / "pkg.xlsx"
    report.write_workbook(path, tables, flagged=flags)
    wb = openpyxl.load_workbook(path)
    ws = wb["Map Database"]
    assert ws["A3"].fill.fgColor.rgb.endswith(report.UNVERIFIED_FILL)
    assert ws["A2"].fill.fill_type is None
    assert ws["A1"].fill.fill_type is None  # header untouched
    assert wb["Organization Table"]["A3"].fill.fill_type == "solid"
    assert wb["Service Table"]["A3"].fill.fill_type is None  # no flags given


def test_package_flags_follow_the_verified_column() -> None:
    verified = _record("A", "nonprofit")
    verified.payload["verification_status"] = "web_verified"
    unverified = _record("B", "nonprofit")
    unverified.payload["verification_status"] = "unverified"
    assert report._verified(verified) and not report._verified(unverified)


def test_tribal_package_goes_in_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openpyxl")
    monkeypatch.setattr(report, "_validation_row", lambda r: {})
    record = _record("Coquille Indian Housing Authority", "tribal_government")
    record.loc = {"v": "x"}
    record.flat = {"v": "x"}
    first = {"flat_header": ["v"], "org_header": ["organization_id"], "loc_header": ["v"]}
    folder = report.tribal_dir(tmp_path)
    assert folder == tmp_path / "tribal"
    paths = report._write_package(folder, "pkg_tribal", [record], first)
    assert paths["workbook"] == tmp_path / "tribal" / "pkg_tribal.xlsx"
    assert paths["workbook"].exists() and paths["flat"].exists()


def _verified_record(name: str, seeded_email: bool) -> "report.Record":
    record = _record(name, "nonprofit")
    record.flat = {"Org_Agency_Name": name, "Email": f"{name}@x.org"}
    record.org = {"organization_id": name, "organziation_email": f"{name}@x.org"}
    record.loc = {"location_id": name}
    record.payload |= {"verification_status": "web_verified", "email": f"{name}@x.org"}
    record.seed = {"email": f"{name}@x.org"} if seeded_email else {}
    return record


def test_unconfirmed_email_on_a_verified_row_gets_a_red_email_cell_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    openpyxl = pytest.importorskip("openpyxl")
    monkeypatch.setattr(report, "_validation_row", lambda r: {})
    first = {
        "flat_header": ["Org_Agency_Name", "Email"],
        "org_header": ["organization_id", "organziation_email"],
        "loc_header": ["location_id"],
    }
    records = [_verified_record("confirmed", True), _verified_record("scraped", False)]
    wb = openpyxl.load_workbook(report._write_package(tmp_path, "pkg", records, first)["workbook"])
    for sheet in ("Map Database", "Organization Table"):
        ws = wb[sheet]
        assert ws["B3"].fill.fgColor.rgb.endswith(report.UNVERIFIED_FILL), sheet
        assert ws["A3"].fill.fill_type is None, sheet
        assert ws["B2"].fill.fill_type is None, sheet
    assert wb["(Main) Location Table"]["A3"].fill.fill_type is None
