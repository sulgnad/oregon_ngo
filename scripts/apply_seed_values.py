"""Re-apply the hand-verified research files to an existing collection.

A full ``collect-counties`` run re-crawls every website, which can take hours.
When only the research files (``data/seeds/``) have changed, this script gets
the same result in seconds: it reads each county's ``<county>_snmp.jsonl``
sidecar (every field of every record from the last collection), merges the
matching research entry over each record exactly as a collection does (the
research value wins; a field the research leaves blank keeps the collected
value), and rewrites that county's tables with the normal export code.

    python scripts/apply_seed_values.py --county Jefferson --county Tillamook

Then rebuild the package with ``build_county_report.py`` as usual.

Organizations in ``data/id_registry.csv`` keep their IDs whatever changes.
Records with no research entry are rewritten unchanged. An organization under a
research file's ``removed:`` list is dropped from its county, and a website that is on the
directory list is cleared along with any text read from it.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from oregon_ngo_scraper import geo  # noqa: E402
from oregon_ngo_scraper.aggregators import is_noise_host  # noqa: E402
from oregon_ngo_scraper.county_storage import county_paths  # noqa: E402
from oregon_ngo_scraper.discovery.seeds import SeedDiscovery  # noqa: E402
from oregon_ngo_scraper.models import Organization, OrgType, Topic  # noqa: E402
from oregon_ngo_scraper.snmp_storage import SnmpCsvStorage  # noqa: E402

SEEDS = REPO / "data" / "seeds"


def from_jsonable(record: dict) -> Organization:
    """Rebuild an :class:`Organization` from one line of the JSONL sidecar."""
    data = {k: v for k, v in record.items() if k not in ("organization_id", "location_id")}
    data["topics"] = {Topic.from_str(t) for t in data.get("topics") or []}
    data["org_type"] = OrgType.from_str(data.get("org_type") or "unknown")
    if data.get("scraped_at"):
        data["scraped_at"] = datetime.fromisoformat(data["scraped_at"])
    return Organization(**data)


def _seed_files(slug: str) -> list[Path]:
    return [SEEDS / "counties" / f"{slug}.yml", SEEDS / "jefferson_tillamook.yml"]


def removed_names(county: str) -> set[str]:
    """Organizations the research files list as removed from ``county``."""
    slug = geo.normalize_place(county)
    names = set()
    for path in _seed_files(slug):
        data = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None) or {}
        names |= {r["name"] for r in data.get("removed") or [] if geo.normalize_place(r.get("county")) == slug}
    return names


def seed_entries(county: str) -> dict[str, Organization]:
    """Research entries that apply to ``county``, by organization name."""
    slug = geo.normalize_place(county)
    files = _seed_files(slug)
    out: dict[str, Organization] = {}
    for path in files:
        for org in SeedDiscovery(path).discover():
            if geo.normalize_place(org.county or "") == slug:
                out.setdefault(org.name, org)
    return out


def without_directory_values(org: Organization) -> Organization:
    """Drop a website that is really a directory, and any text read from it.

    A collection made before a site was added to the directory list can have
    recorded it as an organization's own homepage.
    """
    if is_noise_host(org.website or ""):
        org = replace(org, website=None)
    if is_noise_host(org.mission_source_url or ""):
        org = replace(org, mission=None, values=None, mission_source_url=None, mission_file=None)
    return org


def apply(county: str, output_dir: Path) -> list[str]:
    """Rewrite one county's tables; return the names of the records changed."""
    paths = county_paths(output_dir, county)
    if not paths["jsonl"].exists():
        raise SystemExit(f"{paths['jsonl']} not found: run collect-counties for {county} first")
    records = [
        from_jsonable(json.loads(line))
        for line in paths["jsonl"].read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    seeds = seed_entries(county)
    removed = removed_names(county)
    store = SnmpCsvStorage(
        paths["flat"],
        jsonl_path=paths["jsonl"],
        organization_table_path=paths["organizations"],
        location_table_path=paths["locations"],
        service_table_path=paths["services"],
        service_at_location_table_path=paths["service_at_location"],
    )
    changed = []
    for record in records:
        if record.name in removed:
            changed.append(f"{record.name} (removed)")
            continue
        seed = seeds.get(record.name)
        cleaned = updated = without_directory_values(record)
        if seed:
            # The research values win; where the collected record came from
            # (discovered_via, source_urls) stays as the collection logged it.
            updated = replace(
                seed.merge(cleaned),
                discovered_via=record.discovered_via,
                source_urls=record.source_urls,
            )
        if updated.to_jsonable() != record.to_jsonable():
            changed.append(record.name)
        store.upsert(updated)
    store.flush()
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--county", action="append", required=True, help="County to update; repeatable")
    parser.add_argument("--output-dir", type=Path, default=REPO / "data" / "output")
    args = parser.parse_args(argv)
    for county in args.county:
        changed = apply(county, args.output_dir)
        print(f"{county}: {len(changed)} record(s) updated" + (": " + "; ".join(changed) if changed else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
