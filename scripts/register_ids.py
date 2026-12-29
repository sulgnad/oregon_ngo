"""Add newly collected organizations to the ID list, and retire dropped ones.

    python scripts/register_ids.py --county Jefferson --county Tillamook

Reads each county's ``<county>_snmp.jsonl`` and updates
``data/id_registry.csv``. An organization already on the list keeps its IDs. A
new one is added with the IDs it was just exported with. One that is on the
list but no longer in the county's data is marked retired. Run it when a
package is ready to send, then commit the file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

from apply_seed_values import from_jsonable  # noqa: E402

from oregon_ngo_scraper import id_registry  # noqa: E402
from oregon_ngo_scraper.county_storage import county_paths  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--county", action="append", required=True, help="County to update; repeatable")
    parser.add_argument("--output-dir", type=Path, default=REPO / "data" / "output")
    args = parser.parse_args(argv)
    registry = id_registry.active()
    for county in args.county:
        lines = county_paths(args.output_dir, county)["jsonl"].read_text(encoding="utf-8").splitlines()
        orgs = [from_jsonable(json.loads(line)) for line in lines if line.strip()]
        if not orgs:
            raise SystemExit(f"{county}: no organizations found, nothing changed")
        retired = registry.retire_missing(county, orgs)
        added = [org.name for org in orgs if registry.register(org)]
        print(f"{county}: {len(added)} added, {len(retired)} retired" + (": " + "; ".join(retired) if retired else ""))
    registry.save(id_registry.DEFAULT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
