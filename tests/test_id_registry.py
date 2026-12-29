"""The ID list keeps an organization's exported IDs when its details change."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import pytest

from oregon_ngo_scraper import id_registry, ids, relational
from oregon_ngo_scraper.id_registry import IdRegistry
from oregon_ngo_scraper.models import Organization, Topic

ROOT = Path(__file__).resolve().parents[1]


def _org(**kwargs) -> Organization:
    base = dict(name="Rinehart Clinic", city="Wheeler", county="Tillamook", topics={Topic.MATERNAL_HEALTH})
    base.update(kwargs)
    return Organization(**base)


def _all_ids(org: Organization) -> tuple[str, str, str]:
    return ids.organization_id(org), ids.location_id(org), ids.service_at_location_id(org, "SRV_004")


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> IdRegistry:
    reg = IdRegistry([])
    monkeypatch.setattr(id_registry, "_active", reg)
    return reg


def test_registering_does_not_change_the_ids(registry: IdRegistry) -> None:
    before = _all_ids(_org())
    registry.register(_org())
    assert _all_ids(_org()) == before


def test_new_address_website_and_ein_keep_every_id(registry: IdRegistry) -> None:
    registry.register(_org())
    before = _all_ids(_org())
    after = _org(address="230 Rowe St, Wheeler, OR 97147", website="https://www.rinehartclinic.org", ein="930000000")
    assert _all_ids(after) == before


def test_renamed_organization_keeps_its_ids_through_its_old_name(registry: IdRegistry) -> None:
    registry.register(_org())
    before = _all_ids(_org())
    assert _all_ids(_org(name="Rinehart Health", aka=["Rinehart Clinic"])) == before


def test_office_in_another_county_gets_its_own_location_id(registry: IdRegistry) -> None:
    registry.register(_org())
    assert ids.location_id(_org(county="Clatsop", city="Seaside")) != ids.location_id(_org())


def test_a_merged_organization_does_not_take_over_the_retired_ids(registry: IdRegistry) -> None:
    registry.register(_org(name="Gospel Mission"))
    retired = ids.location_id(_org(name="Gospel Mission"))
    registry.retire_missing("Tillamook", [])
    absorbed = _org(name="Faith Network", aka=["Gospel Mission"])
    assert not registry.contains(absorbed)
    assert ids.location_id(absorbed) != retired


def test_retired_entries_stay_on_file_and_other_counties_are_untouched(registry: IdRegistry) -> None:
    registry.register(_org())
    registry.register(_org(county="Clatsop"))
    assert registry.retire_missing("Tillamook", []) == ["Rinehart Clinic"]
    assert [e.status for e in registry.entries] == ["retired", "active"]


def test_file_round_trips(registry: IdRegistry, tmp_path: Path) -> None:
    registry.register(_org())
    registry.save(tmp_path / "ids.csv")
    assert IdRegistry.load(tmp_path / "ids.csv").entries == registry.entries


def test_missing_file_is_an_empty_registry(tmp_path: Path) -> None:
    assert IdRegistry.load(tmp_path / "none.csv").entries == []


def test_committed_file_is_consistent() -> None:
    entries = IdRegistry.load(id_registry.DEFAULT_PATH).entries
    assert entries
    for e in entries:
        assert e.status in {"active", "retired"}
        assert e.organization_id == str(uuid.uuid5(ids.ORGANIZATION_NAMESPACE, e.organization_key)), e.organization
        assert e.location_id == str(uuid.uuid5(ids.LOCATION_NAMESPACE, e.location_key)), e.organization
    assert len({e.location_id for e in entries}) == len(entries)
    assert len({(e.county, e.organization) for e in entries}) == len(entries)


def test_service_rows_point_at_the_kept_location(registry: IdRegistry) -> None:
    registry.register(_org())
    moved = _org(address="1 New St, Wheeler, OR 97147")
    for row in relational.to_service_at_location_rows(moved):
        assert row["location_id"] == ids.location_id(_org())


# --- organizations removed by decision --------------------------------------

_spec = importlib.util.spec_from_file_location("apply_seed_values_reg", ROOT / "scripts" / "apply_seed_values.py")
apply_seed_values = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(apply_seed_values)


def test_apply_drops_organizations_listed_as_removed(
    registry: IdRegistry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from oregon_ngo_scraper.county_storage import county_paths
    from oregon_ngo_scraper.snmp_storage import SnmpCsvStorage

    seeds = tmp_path / "seeds"
    (seeds / "counties").mkdir(parents=True)
    (seeds / "counties" / "tillamook.yml").write_text(
        'organizations: []\nremoved:\n  - name: "Gospel Mission"\n    county: "Tillamook"\n    reason: "merged"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(apply_seed_values, "SEEDS", seeds)
    paths = county_paths(tmp_path / "out", "Tillamook")
    store = SnmpCsvStorage(paths["flat"], jsonl_path=paths["jsonl"])
    store.upsert(_org())
    store.upsert(_org(name="Gospel Mission"))
    store.flush()
    apply_seed_values.apply("Tillamook", tmp_path / "out")
    text = paths["flat"].read_text(encoding="utf-8")
    assert "Rinehart Clinic" in text and "Gospel Mission" not in text


# --- values collected from a directory site ---------------------------------


@pytest.mark.parametrize("host", ["www.bizapedia.com", "checkmydonation.org", "philanthropy.org", "www.grantwatch.com"])
def test_directory_sites_are_never_a_homepage(host: str) -> None:
    from oregon_ngo_scraper.aggregators import is_noise_host

    assert is_noise_host(host)


def _applied(registry: IdRegistry, tmp_path: Path, org: Organization) -> Organization:
    import json

    from oregon_ngo_scraper.county_storage import county_paths
    from oregon_ngo_scraper.snmp_storage import SnmpCsvStorage

    paths = county_paths(tmp_path, "Tillamook")
    store = SnmpCsvStorage(paths["flat"], jsonl_path=paths["jsonl"])
    store.upsert(org)
    store.flush()
    registry.register(org)
    apply_seed_values.apply("Tillamook", tmp_path)
    return apply_seed_values.from_jsonable(json.loads(paths["jsonl"].read_text(encoding="utf-8")))


def test_apply_clears_a_directory_website_and_its_text(registry: IdRegistry, tmp_path: Path) -> None:
    org = _org(
        name="Zz Shelter", website="https://www.bizapedia.com", address="1 Main St", notes="A shelter.",
        mission="Search Companies", mission_source_url="https://www.bizapedia.com/", mission_file="x.txt",
    )
    before = ids.organization_id(org)
    after = _applied(registry, tmp_path, org)
    assert (after.website, after.mission, after.mission_source_url, after.mission_file) == (None, None, None, None)
    assert (after.address, after.notes) == ("1 Main St", "A shelter.")
    assert ids.organization_id(after) == before


def test_apply_keeps_an_organizations_own_website_and_text(registry: IdRegistry, tmp_path: Path) -> None:
    org = _org(name="Zz Shelter", website="https://zz.org", mission="We help.", mission_source_url="https://zz.org/")
    after = _applied(registry, tmp_path, org)
    assert (after.website, after.mission) == ("https://zz.org", "We help.")


def test_directory_match_is_on_the_whole_domain() -> None:
    """A nonprofit whose domain merely ends the same way is not a directory."""
    from oregon_ngo_scraper.aggregators import is_noise_host

    assert not is_noise_host("https://oregonphilanthropy.org")
    assert is_noise_host("https://projects.propublica.org/nonprofits")
