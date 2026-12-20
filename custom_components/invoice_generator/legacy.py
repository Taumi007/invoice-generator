"""Einmalige Übernahme aus der Vorgängerversion »apartment_rechnungen« (Speicherversion 3).

Die alten Daten und PDFs werden nur gelesen, nie geändert.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from . import model

OLD_DOMAIN = "apartment_rechnungen"
OLD_VERSION = 3
NAMES = {"apartment": "Apartment", "restaurant": "Restaurant"}
STAY = ("apartment",)
OLD_TIP = "trinkgeld"


def convert(old: dict[str, Any]) -> dict[str, Any]:
    """Alter Datenstand (Bereiche) in neuen Datenstand (Firmen)."""
    companies = {}
    for key, area in old["areas"].items():
        s = area["settings"]
        rates = sorted({*model.DEFAULT_VAT_RATES, *(p["vat"] for p in s["positions"])})
        settings = model.clean_settings({
            "name": NAMES.get(key, key.title()), "stay": key in STAY,
            "manual_number": s.get("manual_number", False), "start_number": s["start_number"],
            "vat_rates": rates, "sender": s["company"], "export": {"share": ""},
            # Trinkgeld stand in der alten Version immer am Schluss, ob vorgegeben oder selbst angelegt
            "positions": [{**p, "last": p["id"] == OLD_TIP or p["name"].strip().casefold() == OLD_TIP} for p in s["positions"]],
        })
        invoices = []
        for inv in area["invoices"]:
            new = {k: v for k, v in inv.items() if k not in ("area", "company")}
            # Rechnungen aus Version 0.1 hatten noch keinen Bereich
            invoices.append({**new, "company_id": inv.get("area", key), "sender": inv["company"]})
        # Die alte Version speicherte Adressen nur auf Wunsch: alle Empfänger ins Adressbuch
        contacts = model.contacts_from_invoices(area.get("contacts", []), invoices)
        companies[key] = {"settings": settings, "invoices": model.link_invoices(invoices, contacts), "contacts": contacts}
    return {"companies": companies}


def old_pdf(config_dir: Path, key: str, number: int) -> Path:
    base = config_dir / OLD_DOMAIN
    return (base if key == "apartment" else base / key) / f"Rechnung_{number}.pdf"


def load(config_dir: Path) -> dict[str, Any] | None:
    """Alten Datenstand lesen; None, wenn es keinen gibt."""
    path = config_dir / ".storage" / OLD_DOMAIN
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("version") != OLD_VERSION:
        raise ValueError(f"Speicherversion {raw.get('version')} der Vorgängerversion wird nicht unterstützt; "
                         "bitte zuerst auf apartment_rechnungen 0.5.0 aktualisieren")
    return raw["data"]


def copy_files(config_dir: Path, store: dict[str, Any], files) -> int:
    """Vorhandene PDFs unverändert unter neuem Namen ablegen, Logos übernehmen. Liefert die Zahl der PDFs."""
    copied = 0
    for key, company in store["companies"].items():
        logo = config_dir / "custom_components" / OLD_DOMAIN / "assets" / f"logo_{key}.png"
        if logo.is_file() and files.logo_path(key) is None:
            target = files.root / "logos" / f"{key}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(logo, target)
        for inv in company["invoices"]:
            source, target = old_pdf(config_dir, key, inv["number"]), files.pdf_path(inv)
            if source.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                copied += 1
    return copied
