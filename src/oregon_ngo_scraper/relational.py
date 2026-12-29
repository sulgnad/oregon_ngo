"""Column layout for the workbook's ``Organization`` and ``Location`` tables.

Where :mod:`.snmp` targets the flat ``Map Database`` sheet, this module targets
the normalized side of the same workbook: the ``Organization Table`` and
``(Main) Location Table`` sheets, whose fields are specified in the
``Codebook`` sheet.

It also produces the ``Service Table`` (a fixed taxonomy) and the ``Service
at Location`` sheet, which links each location to the services it offers.
Their layouts follow the example workbook ``SNMP_Databse_Flow.xlsx``.

Column names are copied verbatim from the sheet headers, including their
misspellings (``organziation_description``, ``location_adress``). They are
reproduced rather than corrected so the output can be pasted straight into
the existing sheets; fixing them here would silently misalign the columns.

The sheets key rows as ``ORG_001`` / ``LOC_001``. Per your decision these
carry derived GUIDs instead — see :mod:`.ids` for why.
"""

from __future__ import annotations

from .ids import location_id, organization_id, service_at_location_id
from .models import Organization, Topic
from .snmp import DEFAULT_LANGUAGES, is_postal_address, services_summary


#: ``Organization Table`` header, verbatim. Note that ``organization_name`` is
#: spelled correctly while the four fields after it are not.
ORGANIZATION_COLUMNS: tuple[str, ...] = (
    "organization_id",
    "organization_name",
    "organziation_description",
    "organziation_email",
    "organziation_website",
    "organziation_phone",
)

#: ``(Main) Location Table`` header, verbatim.
LOCATION_COLUMNS: tuple[str, ...] = (
    "location_id",
    "organization_id",
    "location_type",
    "location_name",
    "location_description",
    "location_hours",
    "location_hours_notes",
    "location_adress",
    "location_website",
    "location_phone",
    "location_transportation",
    "location_languages",
    "location_accessibility",
    "location_status",
)

#: Location fields no public web source reliably provides. Emitted empty so a
#: human can fill them in without the column layout shifting, matching how
#: :data:`.snmp.MANUAL_COLUMNS` is handled on the flat sheet.
#:
#: ``location_transportation`` is in here deliberately: the Codebook asks
#: whether it can be scraped, and the answer is no — transit links are not
#: published in any consistent place on these sites.
MANUAL_LOCATION_COLUMNS: frozenset[str] = frozenset(
    {
        "location_hours",
        "location_hours_notes",
        "location_transportation",
        "location_accessibility",
    }
)

#: Allowed values are ``Physical/Virtual/Postal``. The county scoping rule only
#: admits organizations with a physical presence in the county, so locations
#: are ``Physical`` by default.
DEFAULT_LOCATION_TYPE = "Physical"

#: Used when the only known address is a PO Box, typically an organization
#: whose office or shelter location is confidential. The Codebook says postal
#: locations don't appear on the map. The box itself is left out of the export.
POSTAL_LOCATION_TYPE = "Postal"

#: Allowed values are ``Active/Incative`` (sic). Rows are written only for
#: organizations whose sites responded during collection.
DEFAULT_LOCATION_STATUS = "Active"


def to_organization_row(org: Organization) -> dict[str, str]:
    """Map an :class:`Organization` onto the ``Organization Table`` columns."""
    return {
        "organization_id": organization_id(org),
        "organization_name": org.name or "",
        "organziation_description": services_summary(org),
        "organziation_email": org.email or "",
        "organziation_website": org.website or "",
        "organziation_phone": org.phone or "",
    }


def to_location_row(org: Organization) -> dict[str, str]:
    """Map an :class:`Organization`'s primary location onto the location columns.

    The pipeline models one organization as one place, so this emits a single
    location row per organization. The schema supports more, and because
    ``location_id`` is derived from the address (see :func:`.ids.location_key`)
    additional locations can be added later without disturbing existing keys.

    ``location_description`` repeats the organization's summary. For a
    single-location organization the two genuinely describe the same thing,
    and the flat sheet sets the precedent by storing identical text in
    ``Services_Summary`` and ``Org_Agency_Bio``.
    """
    row = {column: "" for column in LOCATION_COLUMNS}
    row.update(
        {
            "location_id": location_id(org),
            "organization_id": organization_id(org),
            "location_type": (
                POSTAL_LOCATION_TYPE
                if is_postal_address(org.address)
                else DEFAULT_LOCATION_TYPE
            ),
            "location_name": org.name or "",
            "location_description": services_summary(org),
            # A PO Box is never exported as an address; the Postal type records
            # that a box is all that is known.
            "location_adress": "" if is_postal_address(org.address) else (org.address or ""),
            "location_website": org.website or "",
            "location_phone": org.phone or "",
            "location_languages": DEFAULT_LANGUAGES,
            "location_status": DEFAULT_LOCATION_STATUS,
        }
    )
    return row


# --- Service and Service at Location ----------------------------------------

#: ``Service Table`` header, verbatim.
SERVICE_COLUMNS: tuple[str, ...] = ("service_id", "name", "description")

#: ``Service at Location`` header, verbatim, including the sheet's
#: ``interprotation_services`` misspelling (the Workflow sheet spells it
#: ``interpretation_services``; the table header is what a paste must match).
SERVICE_AT_LOCATION_COLUMNS: tuple[str, ...] = (
    "service_at_location_id",
    "service_id",
    "location_id",
    "service_description",
    "eligibility_description",
    "application_process",
    "fees_description",
    "interprotation_services",
)

#: Service at Location fields no public web source reliably provides. Every
#: example row fills them, so they are expected; they are left for manual entry.
MANUAL_SERVICE_AT_LOCATION_COLUMNS: frozenset[str] = frozenset(
    {
        "eligibility_description",
        "application_process",
        "fees_description",
        "interprotation_services",
    }
)

#: The ``Service Table``: a fixed taxonomy, copied row for row from the example
#: workbook (SNMP_Databse_Flow.xlsx). Its keys are kept as ``SRV_XXX`` because
#: the list is fixed, so sequential keys cannot shift between runs.
SERVICE_TAXONOMY: tuple[tuple[str, str, str], ...] = (
    ('SRV_001', 'Mental Health Services', 'Counseling, therapy, and psychiatric support for individuals and families experiencing mental health challenges.'),
    ('SRV_002', 'Food & Nutrition Services', 'Emergency food boxes, meals, and nutritional assistance for community members in need.'),
    ('SRV_003', 'Housing & Shelter Assistance', 'Emergency shelter, transitional housing, and support for individuals and families experiencing homelessness.'),
    ('SRV_004', 'Medical Care', 'Primary and preventive health care services including physical exams, urgent care, and chronic disease management.'),
    ('SRV_005', 'Dental Care', 'Preventive and restorative dental services for uninsured and underserved community members.'),
    ('SRV_006', 'Employment Assistance', 'Job placement, resume writing, career counseling, and workforce development training.'),
    ('SRV_007', 'Education Services', 'Adult literacy, GED preparation, tutoring, and continuing education programs for learners of all ages.'),
    ('SRV_008', 'Childcare & Early Education Services', 'Licensed childcare, Head Start, and early childhood development programs for families.'),
    ('SRV_009', 'Financial Assistance', 'Emergency financial aid for rent, utilities, medical bills, and other critical needs.'),
    ('SRV_010', 'Transportation Assistance', 'Rides to medical appointments, transit vouchers, and information on public transportation options.'),
    ('SRV_011', 'Community Support Services', 'Drop-in programs, resource navigation, case management, and general community wellness programming.'),
    ('SRV_012', 'Crisis Intervention & Advocacy', '24/7 crisis lines, emergency intervention, and advocacy for people in immediate need.'),
    ('SRV_013', 'Disability Services', 'Case management, in-home support, and community integration services for people with disabilities.'),
    ('SRV_014', 'Substance Use Treatment', 'Inpatient and outpatient addiction recovery, detox services, and peer support programs.'),
    ('SRV_015', 'Legal Aid Services', 'Free or low-cost civil legal assistance, representation, and self-help resources for qualifying residents.'),
    ('SRV_016', 'Veteran Services', 'Benefits assistance, housing support, and counseling for veterans and military families.'),
    ('SRV_017', 'Youth Programs', 'After-school activities, mentorship, summer camps, and enrichment programs for youth ages 6-18.'),
    ('SRV_018', 'Senior Services', 'Meals on wheels, transportation, social activities, and care coordination for adults 60 and older.'),
    ('SRV_019', 'Immigration & Refugee Services', 'Legal assistance, interpretation, cultural orientation, and resettlement services for immigrants and refugees.'),
    ('SRV_020', 'Domestic Violence Services', 'Emergency shelter, safety planning, advocacy, and counseling for survivors of domestic violence and sexual assault.'),
)

_SERVICE_NAMES: dict[str, str] = {sid: name for sid, name, _ in SERVICE_TAXONOMY}

#: Topic -> Service Table key. DSV maps to Domestic Violence Services only,
#: not also Crisis Intervention & Advocacy (SRV_012), by project decision
#: (2026-12-16).
TOPIC_TO_SERVICE_ID: dict[Topic, str] = {
    Topic.DSV: "SRV_020",
    Topic.HOUSING: "SRV_003",
    Topic.MATERNAL_HEALTH: "SRV_004",
}


def service_rows() -> list[dict[str, str]]:
    """Every ``Service Table`` row, in key order."""
    return [
        dict(zip(SERVICE_COLUMNS, row)) for row in SERVICE_TAXONOMY
    ]


def service_ids(org: Organization) -> list[str]:
    """The Service Table keys an organization's topics map to, sorted."""
    return sorted({TOPIC_TO_SERVICE_ID[t] for t in org.topics})


def to_service_at_location_rows(org: Organization) -> list[dict[str, str]]:
    """One ``Service at Location`` row per service offered at the org's location.

    The description follows the example workbook's pattern,
    ``"<Service> provided at <Organization>."``.
    """
    rows = []
    for sid in service_ids(org):
        row = {column: "" for column in SERVICE_AT_LOCATION_COLUMNS}
        row.update(
            {
                "service_at_location_id": service_at_location_id(org, sid),
                "service_id": sid,
                "location_id": location_id(org),
                "service_description": f"{_SERVICE_NAMES[sid]} provided at {org.name}.",
            }
        )
        rows.append(row)
    return rows
