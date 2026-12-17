"""The workbook's ``Service Table`` and ``Service at Location`` sheets.

Layouts follow the example workbook (``SNMP_Databse_Flow.xlsx``): the Service
Table is a fixed 20-row taxonomy and Service at Location links each location
to the services it offers.
"""

from __future__ import annotations

import csv
import uuid
from pathlib import Path

import pytest

from oregon_ngo_scraper import relational
from oregon_ngo_scraper.county_storage import county_paths
from oregon_ngo_scraper.ids import location_id, service_at_location_id
from oregon_ngo_scraper.models import Organization, OrgType, Topic
from oregon_ngo_scraper.snmp_storage import SnmpCsvStorage


WORKBOOK = Path.home() / "Downloads" / "SNMP_Main.xlsx"


def _org(**overrides) -> Organization:
    fields = dict(
        name="Haven House",
        website="https://havenhouse.example.org",
        address="12 Main St, Albany, OR 97321",
        city="Albany",
        county="Linn",
        topics={Topic.DSV, Topic.HOUSING},
        org_type=OrgType.NONPROFIT,
    )
    fields.update(overrides)
    return Organization(**fields)


# --- layout -----------------------------------------------------------------


def test_service_columns_are_the_sheet_headers() -> None:
    assert relational.SERVICE_COLUMNS == ("service_id", "name", "description")


def test_service_at_location_columns_keep_the_sheet_misspelling() -> None:
    assert relational.SERVICE_AT_LOCATION_COLUMNS == (
        "service_at_location_id",
        "service_id",
        "location_id",
        "service_description",
        "eligibility_description",
        "application_process",
        "fees_description",
        "interprotation_services",
    )


def test_taxonomy_has_twenty_sequential_services() -> None:
    ids = [row[0] for row in relational.SERVICE_TAXONOMY]
    assert ids == [f"SRV_{n:03d}" for n in range(1, 21)]


def test_service_rows_are_the_whole_taxonomy() -> None:
    rows = relational.service_rows()
    assert len(rows) == 20
    assert rows[19] == {
        "service_id": "SRV_020",
        "name": "Domestic Violence Services",
        "description": relational.SERVICE_TAXONOMY[19][2],
    }


# --- topic mapping ----------------------------------------------------------


def test_dsv_maps_to_domestic_violence_services_only() -> None:
    assert relational.TOPIC_TO_SERVICE_ID[Topic.DSV] == "SRV_020"
    assert relational.service_ids(_org(topics={Topic.DSV})) == ["SRV_020"]


def test_housing_and_maternal_health_mappings() -> None:
    assert relational.TOPIC_TO_SERVICE_ID[Topic.HOUSING] == "SRV_003"
    assert relational.TOPIC_TO_SERVICE_ID[Topic.MATERNAL_HEALTH] == "SRV_004"


def test_every_topic_has_a_service() -> None:
    assert set(relational.TOPIC_TO_SERVICE_ID) == set(Topic)


def test_service_ids_are_sorted_and_unique() -> None:
    org = _org(topics={Topic.MATERNAL_HEALTH, Topic.DSV, Topic.HOUSING})
    assert relational.service_ids(org) == ["SRV_003", "SRV_004", "SRV_020"]


# --- rows -------------------------------------------------------------------


def test_one_row_per_service_at_the_location() -> None:
    org = _org()
    rows = relational.to_service_at_location_rows(org)
    assert [r["service_id"] for r in rows] == ["SRV_003", "SRV_020"]
    assert {r["location_id"] for r in rows} == {location_id(org)}
    assert all(tuple(r) == relational.SERVICE_AT_LOCATION_COLUMNS for r in rows)


def test_service_description_follows_the_workbook_pattern() -> None:
    rows = relational.to_service_at_location_rows(_org(topics={Topic.DSV}))
    assert rows[0]["service_description"] == "Domestic Violence Services provided at Haven House."


def test_fields_no_public_source_gives_are_left_blank() -> None:
    row = relational.to_service_at_location_rows(_org(topics={Topic.HOUSING}))[0]
    for column in relational.MANUAL_SERVICE_AT_LOCATION_COLUMNS:
        assert row[column] == ""


def test_org_without_topics_has_no_service_rows() -> None:
    assert relational.to_service_at_location_rows(_org(topics=set())) == []


# --- ids --------------------------------------------------------------------


def test_service_at_location_id_is_deterministic_uuid5() -> None:
    org = _org()
    first = service_at_location_id(org, "SRV_020")
    assert first == service_at_location_id(_org(), "SRV_020")
    assert uuid.UUID(first).version == 5


def test_service_at_location_id_differs_by_service_and_location() -> None:
    org = _org()
    moved = _org(address="99 Elm St, Lebanon, OR 97355", city="Lebanon")
    ids = {
        service_at_location_id(org, "SRV_020"),
        service_at_location_id(org, "SRV_003"),
        service_at_location_id(moved, "SRV_020"),
    }
    assert len(ids) == 3


def test_service_at_location_id_never_equals_a_location_id() -> None:
    org = _org()
    assert service_at_location_id(org, "SRV_020") != location_id(org)


# --- storage ----------------------------------------------------------------


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_storage_writes_both_service_tables(tmp_path: Path) -> None:
    storage = SnmpCsvStorage(
        tmp_path / "flat.csv",
        location_table_path=tmp_path / "locs.csv",
        service_table_path=tmp_path / "services.csv",
        service_at_location_table_path=tmp_path / "sal.csv",
    )
    storage.upsert(_org())
    storage.upsert(_org(name="Bright Start", website="https://brightstart.example.org",
                        address="5 Oak St, Albany, OR 97321", topics={Topic.MATERNAL_HEALTH}))
    storage.flush()

    services = _read(tmp_path / "services.csv")
    assert len(services) == 20
    sal = _read(tmp_path / "sal.csv")
    assert len(sal) == 3
    locations = {r["location_id"] for r in _read(tmp_path / "locs.csv")}
    assert {r["location_id"] for r in sal} <= locations
    assert {r["service_id"] for r in sal} <= {r["service_id"] for r in services}


def test_service_tables_are_optional(tmp_path: Path) -> None:
    storage = SnmpCsvStorage(tmp_path / "flat.csv")
    storage.upsert(_org())
    storage.flush()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["flat.csv"]


def test_county_paths_include_the_service_tables(tmp_path: Path) -> None:
    paths = county_paths(tmp_path, "Hood River")
    assert paths["services"] == tmp_path / "hood-river" / "hood-river_snmp_services.csv"
    assert paths["service_at_location"].name == "hood-river_snmp_service_at_location.csv"


# --- schema fidelity --------------------------------------------------------


def _sheet_rows(sheet: str) -> list[tuple]:
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(WORKBOOK, read_only=True, data_only=True)
    if sheet not in wb.sheetnames:
        pytest.skip(f"{sheet!r} not in this workbook")
    return [r for r in wb[sheet].iter_rows(values_only=True) if any(c is not None for c in r)]


@pytest.mark.skipif(not WORKBOOK.exists(), reason="SNMP_Main.xlsx not available")
def test_service_table_matches_the_workbook() -> None:
    rows = _sheet_rows("Service Table")
    assert tuple(str(c) for c in rows[0] if c is not None) == relational.SERVICE_COLUMNS
    assert [tuple(r[:3]) for r in rows[1:]] == list(relational.SERVICE_TAXONOMY)


@pytest.mark.skipif(not WORKBOOK.exists(), reason="SNMP_Main.xlsx not available")
def test_service_at_location_header_matches_the_workbook() -> None:
    header = _sheet_rows("Service at Location")[0]
    assert tuple(str(c) for c in header if c is not None) == relational.SERVICE_AT_LOCATION_COLUMNS
