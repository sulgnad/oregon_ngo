"""The list of IDs already handed out, so they survive corrections.

Exported IDs are hashed from an organization's identity and address (see
:mod:`.ids`). On its own that means correcting an address, or adding a website,
changes an ID that someone else's map already links to. ``data/id_registry.csv``
prevents this: it records the values each exported ID was first hashed from,
and an organization on the list keeps using them whatever its details say now.

One row is one organization in one county. Rows are matched by county and
name; a renamed organization is found through its old name in ``aka``. An
organization that is dropped is marked ``retired`` rather than deleted, which
keeps a record of its IDs and stops the organization that absorbed it (and
lists its name as an ``aka``) from taking them over.

``scripts/register_ids.py`` adds and retires rows; nothing writes the file as a
side effect of a collection or a report.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Iterable

from . import geo, ids
from .discovery.base import normalize_name
from .models import Organization


DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "id_registry.csv"

ACTIVE = "active"
RETIRED = "retired"


@dataclass(frozen=True)
class Entry:
    county: str
    organization: str
    status: str
    organization_id: str
    location_id: str
    organization_key: str
    location_key: str


class IdRegistry:
    def __init__(self, entries: Iterable[Entry]) -> None:
        self.entries: list[Entry] = list(entries)

    @classmethod
    def load(cls, path: Path) -> "IdRegistry":
        if not Path(path).exists():
            return cls([])
        with Path(path).open(newline="", encoding="utf-8") as handle:
            return cls(Entry(**row) for row in csv.DictReader(handle))

    def save(self, path: Path) -> None:
        with Path(path).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=[f.name for f in fields(Entry)], lineterminator="\n")
            writer.writeheader()
            for entry in sorted(self.entries, key=lambda e: (e.county, e.organization.lower())):
                writer.writerow(asdict(entry))

    def find(self, org: Organization) -> Entry | None:
        county = geo.normalize_place(org.county)
        here = [e for e in self.entries if geo.normalize_place(e.county) == county]
        name = normalize_name(org.name)
        for entry in here:
            if normalize_name(entry.organization) == name:
                return entry
        former = {normalize_name(a) for a in org.aka}
        for entry in here:
            if entry.status == ACTIVE and normalize_name(entry.organization) in former:
                return entry
        return None

    def contains(self, org: Organization) -> bool:
        return self.find(org) is not None

    def register(self, org: Organization) -> bool:
        """Record ``org``'s current IDs; ``False`` if it was already listed."""
        found = self.find(org)
        if found is not None:
            if found.status == RETIRED:
                self.entries[self.entries.index(found)] = replace(found, status=ACTIVE)
            return False
        organization_key = ids.derived_organization_key(org)
        location_key = ids.derived_location_key(org)
        self.entries.append(
            Entry(
                county=org.county or "",
                organization=org.name,
                status=ACTIVE,
                organization_id=ids.guid(ids.ORGANIZATION_NAMESPACE, organization_key),
                location_id=ids.guid(ids.LOCATION_NAMESPACE, location_key),
                organization_key=organization_key,
                location_key=location_key,
            )
        )
        return True

    def retire_missing(self, county: str, present: Iterable[Organization]) -> list[str]:
        """Retire ``county``'s entries that no organization in ``present`` uses."""
        used = [self.find(org) for org in present]
        retired = []
        for index, entry in enumerate(self.entries):
            same_county = geo.normalize_place(entry.county) == geo.normalize_place(county)
            if same_county and entry.status == ACTIVE and entry not in used:
                self.entries[index] = replace(entry, status=RETIRED)
                retired.append(entry.organization)
        return retired


_active: IdRegistry | None = None


def active() -> IdRegistry:
    """The registry IDs are read from; the committed file, loaded once."""
    global _active
    if _active is None:
        _active = IdRegistry.load(DEFAULT_PATH)
    return _active
