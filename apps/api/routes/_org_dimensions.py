"""How a person maps onto a reporting dimension (department, location, grade) — in ONE place.

Reports and workforce planning read people only through `dimension_of` and `label_of`. Today the answers
come from the person's record attributes (`org_unit`, `location`, `grade`). When the org model (legal
entities, branches, departments) lands, only this file changes: point `dimension_of(person, "department")`
at the person's department in the org model and every report, filter and plan follows.

The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

from typing import Any

DIMENSIONS = ("department", "location", "grade")

# Display names for today's codes. Labels only: nothing is decided from them.
_DEPARTMENT_NAMES = {"ENG": "Engineering", "DATA": "Data", "PRODUCT": "Product", "FIN": "Finance", "SALES": "Sales",
                     "OPS": "Operations", "HR": "HR", "LEGAL": "Legal"}
_LOCATION_NAMES = {"IN-KA": "Bengaluru", "IN-HR": "Gurugram", "IN-MH": "Mumbai", "IN-TG": "Hyderabad",
                   "IN-DL": "Delhi", "AE-DU": "Dubai"}


def _attrs(person: dict[str, Any]) -> dict[str, Any]:
    return person.get("attrs") or {}


def dimension_of(person: dict[str, Any], dimension: str) -> str | None:
    """The person's value for one dimension: department, location or grade."""
    attrs = _attrs(person)
    if dimension == "department":
        return attrs.get("org_unit")
    if dimension == "location":
        return attrs.get("location")
    if dimension == "grade":
        return attrs.get("grade")
    raise KeyError(f"unknown dimension {dimension}")


def label_of(dimension: str, value: str | None) -> str:
    if value is None:
        return "Not set"
    if dimension == "department":
        return _DEPARTMENT_NAMES.get(value, value)
    if dimension == "location":
        return _LOCATION_NAMES.get(value, value)
    return value


def status_of(person: dict[str, Any]) -> str:
    """active | pre_joining | exited (whatever the record says)."""
    return _attrs(person).get("status") or "active"


def joined_on(person: dict[str, Any]) -> str | None:
    return _attrs(person).get("date_of_joining")


def left_on(person: dict[str, Any]) -> str | None:
    return _attrs(person).get("last_working_day") if status_of(person) == "exited" else None


def employees(k: Any) -> list[dict[str, Any]]:
    """Everyone who is or was employed (not candidates or sourced pointers)."""
    return k.sor.people("employee", limit=100000)


def in_scope(person: dict[str, Any], user: dict[str, Any]) -> bool:
    """A user with org units ["*"] sees everyone; anyone else sees only their own departments."""
    units = user.get("org_units") or []
    return "*" in units or dimension_of(person, "department") in units
