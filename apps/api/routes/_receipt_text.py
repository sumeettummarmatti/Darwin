"""Read a photo of a bill on this server (Tesseract) and pick out who was paid, when, how much and the tax.

The fields only fill the form; the person checks them, and the expense rules decide as always. A field that cannot be
told for certain is left empty: an empty box is better than a wrong amount.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
NUMBER = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d{1,2})?(?![\w%]|[.,]\d|\s*%)")       # never a percentage or part of a code
FINAL_TOTAL = re.compile(r"grand\s*total|amount\s*(?:due|payable|paid)|(?:net|total)\s*payable|bill\s*amount|net\s*amount", re.I)
TOTAL = re.compile(r"\btotal\b", re.I)
NOT_THE_TOTAL = re.compile(r"\bsub\W*total|items?\b|qty|quantity|tax|gst|vat|saving|discount|before", re.I)
TAX = re.compile(r"\b(?:CGST|SGST|IGST|UTGST|GST|VAT|service\s+tax|tax)\b", re.I)
NOT_TAX = re.compile(r"invoice|\bno\b|number|\breg|gstin|taxable|before|incl|total", re.I)
NOT_A_NAME = re.compile(r"receipt|invoice|gstin|\bgst\b|bill\s+no|^\W*\d", re.I)


def installed() -> str | None:
    return os.environ.get("SETU_TESSERACT_CMD") or shutil.which("tesseract")


def read(kind: str, raw: bytes) -> str | None:
    """The text on the picture, or None when it could not be read."""
    with tempfile.TemporaryDirectory(prefix="receipt-") as folder:
        picture = Path(folder) / ("receipt.png" if kind == "image/png" else "receipt.jpg")
        picture.write_bytes(raw)
        try:
            done = subprocess.run([installed() or "tesseract", str(picture), "stdout", "-l", "eng", "--psm", "6"],
                                  capture_output=True, text=True, errors="replace", timeout=20, check=False)
        except (subprocess.TimeoutExpired, OSError):
            return None
    return done.stdout if done.returncode == 0 else None


def _numbers(line: str) -> list[str]:
    return NUMBER.findall(line)


def _value(number: str) -> float:
    return float(number.replace(",", ""))


def _day(text: str) -> str | None:
    """The first date on the bill. Indian bills put the day first."""
    for m in re.finditer(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b|\b(\d{1,2})[\s./-]+(\d{1,2}|[A-Za-z]{3,9})[\s./,-]+(20\d{2}|\d{2})\b", text):
        year, month, day = (m[1], m[2], m[3]) if m[1] else (m[6], m[5], m[4])
        if not month.isdigit():
            if month[:3].lower() not in MONTHS:
                continue
            month = MONTHS.index(month[:3].lower()) + 1
        try:
            return date(int(year) + (2000 if len(year) == 2 else 0), int(month), int(day)).isoformat()
        except ValueError:
            continue
    return None


def _amount(lines: list[str]) -> float | None:
    final = [i for i, line in enumerate(lines) if FINAL_TOTAL.search(line)]
    plain = [i for i, line in enumerate(lines) if TOTAL.search(line) and not NOT_THE_TOTAL.search(line)]
    for i in reversed(final or plain):
        found = _numbers(lines[i]) or (_numbers(lines[i + 1]) if i + 1 < len(lines) and not re.search(r"[A-Za-z]{3}", lines[i + 1]) else [])
        if found:
            return _value(found[-1])
    return None


def _tax(lines: list[str]) -> float | None:
    """The tax lines added up. Only amounts with paise count, so a registration or bill number is never taken for tax."""
    parts = [_value(n[-1]) for line in lines if TAX.search(line) and not NOT_TAX.search(line)
             and (n := [x for x in _numbers(line) if "." in x])]
    return round(sum(parts), 2) if parts else None


def fields(text: str) -> dict[str, Any]:
    lines = [line for line in (re.sub(r"\s+", " ", raw).strip(" |:;") for raw in text.splitlines()) if line]
    currency = "INR" if re.search(r"₹|\bINR\b|\bRs\b|GST", text, re.I) else "USD" if re.search(r"\$|\bUSD\b", text) else None
    name = next((line for line in lines[:6] if re.search(r"[A-Za-z]{3}", line) and not NOT_A_NAME.search(line)), None)
    return checked({"merchant": name, "day": _day(text), "amount": _amount(lines), "currency": currency, "tax": _tax(lines)})


def checked(found: dict[str, Any]) -> dict[str, Any]:
    """Keep only values of the right kind. Used for both readers; anything doubtful becomes empty."""
    def number(value: Any) -> float | None:
        return round(float(value), 2) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 10_000_000 else None

    try:
        day = date.fromisoformat(str(found.get("day"))).isoformat()
    except ValueError:
        day = None
    amount, tax = number(found.get("amount")), number(found.get("tax"))
    currency = str(found.get("currency") or "").upper()
    return {"merchant": str(found.get("merchant") or "").strip()[:80] or None, "day": day, "amount": amount,
            "currency": currency if re.fullmatch(r"[A-Z]{3}", currency) else None,
            "tax": tax if tax and amount and tax < amount else None}
