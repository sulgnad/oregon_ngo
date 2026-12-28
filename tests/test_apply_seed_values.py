import importlib.util
import json
from pathlib import Path

from oregon_ngo_scraper.models import Organization, OrgType, Topic

_spec = importlib.util.spec_from_file_location(
    "apply_seed_values", Path(__file__).resolve().parents[1] / "scripts" / "apply_seed_values.py"
)
apply_seed_values = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(apply_seed_values)


def test_jsonl_record_round_trips() -> None:
    org = Organization(
        name="Tides of Change",
        website="https://tidesofchangenw.org",
        address="1902 2nd St, Tillamook, OR 97141",
        city="Tillamook",
        county="Tillamook",
        topics={Topic.DSV},
        org_type=OrgType.NONPROFIT,
        discovered_via=["seeds:tillamook"],
    )
    line = json.dumps({"organization_id": "x", "location_id": "y", **org.to_jsonable()})
    assert apply_seed_values.from_jsonable(json.loads(line)).to_jsonable() == org.to_jsonable()
