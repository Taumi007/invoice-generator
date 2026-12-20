"""Rechenlogik und Prüfung, ohne Home Assistant. Alle Beträge in Cent."""

from __future__ import annotations

from copy import deepcopy
from datetime import date
import re
from typing import Any
import uuid

UNITS = ("pauschal", "piece", "person", "night", "person_night")
PER_PERSON = ("person", "person_night")
PER_NIGHT = ("night", "person_night")
CONTACT_FIELDS = ("salutation", "name", "street", "city", "country", "email")
EMAIL_PATTERN = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")
SENDER_FIELDS = ("owner", "street", "city", "country", "company", "phone", "website", "email",
                 "bank", "iban", "bic", "uid", "note")
DEFAULT_VAT_RATES = (0, 10, 13, 20)
MAIL_METHODS = ("mailto", "eml")
DEFAULT_MAIL = {"subject": "", "body": "", "method": "mailto", "download": True}
MAX_NUMBER = 999_999_999_999
MAX_CENTS = 100_000_000
MAX_COMPANIES = 20
# auto: fortlaufend, ohne Eingabe; suggest: vorausgefüllt und änderbar; manual: immer von Hand (z. B. Registrierkasse)
NUMBER_MODES = ("auto", "suggest", "manual")
# Name einer Netzwerkfreigabe in Home Assistant (Einstellungen > System > Speicher)
SHARE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
# Ordner auf der Freigabe: Unterordner mit / getrennt, Platzhalter aus dem Rechnungsdatum
DEFAULT_FOLDER = "{jahr}"
FOLDER_FIELDS = ("jahr", "monat", "quartal")
_FOLDER_PART = re.compile(r"(?:[\w \-.()&+,]|\{(?:" + "|".join(FOLDER_FIELDS) + r")\})+")
EXPORT_FORMAT = "invoice_generator"
EXPORT_VERSION = 1


class InvoiceError(ValueError):
    """Eingabefehler mit Text für die Oberfläche."""


def _text(value: Any, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def _lines(value: Any, limit: int) -> str:
    """Mehrzeiliger Text: Zeilenumbrüche bleiben, Leerraum am Zeilenende und mehr als eine Leerzeile fallen weg."""
    lines = [" ".join(line.split()) for line in str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:limit]


def _int(value: Any, label: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
        raise InvoiceError(f"{label}: ganze Zahl erwartet")
    if not low <= value <= high:
        raise InvoiceError(f"{label}: Wert muss zwischen {low} und {high} liegen")
    return int(value)


def _cents(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvoiceError(f"{label}: Betrag fehlt")
    if value != int(value) or not 0 <= value <= MAX_CENTS:
        raise InvoiceError(f"{label}: ungültiger Betrag")
    return int(value)


def _date(value: Any, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as err:
        raise InvoiceError(f"{label}: Datum fehlt oder ist ungültig") from err


# ------------------------------------------------------------ Firmen und Einstellungen

def empty_store() -> dict[str, Any]:
    return {"companies": {}}


def default_settings(name: str = "", stay: bool = False) -> dict[str, Any]:
    return {
        "name": name, "stay": stay, "number_mode": "auto", "start_number": 1,
        "vat_rates": list(DEFAULT_VAT_RATES), "sender": dict.fromkeys(SENDER_FIELDS, ""),
        "positions": [], "export": {"share": "", "folder": DEFAULT_FOLDER}, "mail": dict(DEFAULT_MAIL),
    }


def add_company(store: dict[str, Any], raw: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Neue Firma mit leeren Einstellungen; liefert den neuen Datenstand und die ID."""
    if len(store["companies"]) >= MAX_COMPANIES:
        raise InvoiceError(f"Höchstens {MAX_COMPANIES} Firmen")
    settings = clean_settings(default_settings(raw.get("name"), bool(raw.get("stay"))))
    company_id = uuid.uuid4().hex[:8]
    company = {"settings": settings, "invoices": [], "contacts": []}
    return {**store, "companies": {**store["companies"], company_id: company}}, company_id


def delete_company(store: dict[str, Any], company_id: str) -> dict[str, Any]:
    """Nur ohne Rechnungen: Rechnungen sind aufbewahrungspflichtig."""
    if store["companies"][company_id]["invoices"]:
        raise InvoiceError("Eine Firma mit Rechnungen kann nicht gelöscht werden")
    return {**store, "companies": {k: v for k, v in store["companies"].items() if k != company_id}}


def _vat_rates(raw: Any) -> list[int]:
    if not isinstance(raw, list) or not raw:
        raise InvoiceError("Mindestens einen Steuersatz angeben")
    rates = sorted({_int(v, "Steuersatz", 0, 99) for v in raw})
    if len(rates) > 6:
        raise InvoiceError("Höchstens 6 Steuersätze")
    return rates


def clean_settings(raw: dict[str, Any]) -> dict[str, Any]:
    name = _text(raw.get("name"), 40)
    if not name:
        raise InvoiceError("Die Firma braucht einen Namen")
    stay = bool(raw.get("stay"))
    rates = _vat_rates(raw.get("vat_rates"))
    sender_raw = raw.get("sender") or {}
    sender = {k: _text(sender_raw.get(k), 600 if k == "note" else 120) for k in SENDER_FIELDS}
    export = raw.get("export") or {}
    share = _text(export.get("share"), 64)
    folder = clean_folder(export.get("folder", DEFAULT_FOLDER))
    if share and not SHARE_PATTERN.fullmatch(share):
        raise InvoiceError("Freigabename: nur Buchstaben, Ziffern, Punkt, Binde- und Unterstrich, ohne Leerzeichen")
    positions, seen = [], set()
    for p in raw.get("positions") or []:
        label = _text(p.get("name"), 80)
        if not label:
            raise InvoiceError("Jede Position braucht eine Bezeichnung")
        if p.get("unit") not in UNITS:
            raise InvoiceError(f"{label}: unbekannte Berechnung")
        if not stay and p["unit"] in PER_NIGHT:
            raise InvoiceError(f"{label}: Berechnung pro Nacht gibt es nur mit An- und Abreise")
        if p.get("vat") not in rates:
            raise InvoiceError(f"{label}: Steuersatz {p.get('vat')} % ist nicht eingestellt")
        variable = bool(p.get("variable"))
        pid = _text(p.get("id"), 40) or uuid.uuid4().hex[:8]
        if pid in seen:
            pid = uuid.uuid4().hex[:8]
        seen.add(pid)
        positions.append({
            "id": pid, "name": label, "unit": p["unit"], "variable": variable,
            "price": None if variable else _cents(p.get("price"), label),
            "vat": p["vat"], "preselected": bool(p.get("preselected")), "last": bool(p.get("last")),
        })
    return {
        "name": name, "stay": stay,
        # manual_number: Einstellung bis Version 1.0
        "number_mode": raw.get("number_mode") if raw.get("number_mode") in NUMBER_MODES
        else "manual" if raw.get("manual_number") else "auto",
        "start_number": _int(raw.get("start_number"), "Startnummer", 1, MAX_NUMBER),
        "vat_rates": rates, "sender": sender, "positions": positions,
        "export": {"share": share, "folder": folder},
        "mail": clean_mail(raw.get("mail")),
    }


def clean_folder(raw: Any) -> str:
    """Ordnerpfad auf der Freigabe prüfen, z. B. »Buchhaltung/{jahr}/Ausgang«; leer heißt: direkt in die Freigabe."""
    text = _text(raw, 200).replace("\\", "/")
    parts = [p.strip() for p in text.split("/") if p.strip()]
    if len(parts) > 6:
        raise InvoiceError("Ordner auf der Freigabe: höchstens 6 Ebenen")
    for part in parts:
        unknown = [m for m in re.findall(r"\{([^}]*)\}", part) if m not in FOLDER_FIELDS]
        if unknown:
            raise InvoiceError(f"Ordner auf der Freigabe: unbekannter Platzhalter {{{unknown[0]}}}")
        if part.strip(".") == "" or part.endswith(".") or not _FOLDER_PART.fullmatch(part):
            raise InvoiceError(f"Ordner auf der Freigabe: »{part}« geht nicht. Erlaubt sind Buchstaben, Ziffern, Leerzeichen und - _ . ( ) & + ,")
    return "/".join(parts)


def clean_mail(raw: Any) -> dict[str, Any]:
    """Vorlage für die E-Mail zur Rechnung; leer heißt: nur der Betreff mit der Nummer.

    method: "mailto" öffnet einen Link (ohne Anhang), "eml" lädt einen Entwurf mit dem PDF im Anhang herunter.
    """
    raw = raw if isinstance(raw, dict) else {}
    return {"subject": _text(raw.get("subject"), 200), "body": _lines(raw.get("body"), 2000),
            "method": raw.get("method") if raw.get("method") in MAIL_METHODS else "mailto",
            "download": bool(raw.get("download", True))}


# ------------------------------------------------------------ Nummern

def _outdated(settings: dict[str, Any]) -> bool:
    return (not {"number_mode", "mail"} <= settings.keys() or "method" not in settings["mail"]
            or "folder" not in settings.get("export", {}))


def upgrade(store: dict[str, Any]) -> dict[str, Any]:
    """Gespeicherte Daten älterer Versionen auf den aktuellen Stand bringen."""
    return {**store, "companies": {cid: {**c, "settings": clean_settings(c["settings"])} if _outdated(c["settings"]) else c
                                   for cid, c in store["companies"].items()}}


def next_number(company: dict[str, Any]) -> int:
    """Startnummer, sonst höchste vergebene Nummer + 1 – nie doppelt."""
    highest = max((i["number"] for i in company["invoices"]), default=0)
    return max(company["settings"]["start_number"], highest + 1)


def pick_number(company: dict[str, Any], draft: dict[str, Any]) -> int:
    """Automatisch weiterzählen oder die im Assistenten eingegebene Nummer prüfen."""
    mode = company["settings"]["number_mode"]
    if mode == "auto" or (mode == "suggest" and draft.get("number") is None):
        return next_number(company)
    number = _int(draft.get("number"), "Rechnungsnummer", 1, MAX_NUMBER)
    if any(i["number"] == number for i in company["invoices"]):
        raise InvoiceError(f"Die Rechnungsnummer {number} gibt es schon")
    return number


# ------------------------------------------------------------ Adressbuch

def contacts_from_invoices(contacts: list[dict[str, Any]], invoices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Empfänger, die noch nicht im Adressbuch stehen, mit der Adresse der jüngsten Rechnung ergänzen."""
    known = {c["name"].casefold() for c in contacts}
    added = list(contacts)
    for inv in sorted(invoices, key=lambda i: i["date"], reverse=True):
        name = inv["guest"]["name"]
        if name and name.casefold() not in known:
            known.add(name.casefold())
            added = put_contact(added, inv["guest"], None)
    return added


def clean_contact(raw: dict[str, Any]) -> dict[str, Any]:
    contact = {k: _text(raw.get(k)) for k in CONTACT_FIELDS}
    if not contact["name"]:
        raise InvoiceError("Name fehlt")
    if contact["email"] and not EMAIL_PATTERN.fullmatch(contact["email"]):
        raise InvoiceError(f"Die E-Mail-Adresse {contact['email']} ist ungültig")
    return contact


def put_contact(contacts: list[dict[str, Any]], raw: dict[str, Any], contact_id: str | None) -> list[dict[str, Any]]:
    """Eintrag mit dieser ID ersetzen, sonst neu anlegen."""
    contact = clean_contact(raw)
    if contact_id and any(c["id"] == contact_id for c in contacts):
        return [{"id": contact_id, **contact} if c["id"] == contact_id else c for c in contacts]
    return [*contacts, {"id": uuid.uuid4().hex, **contact}]


def match_contact(contacts: list[dict[str, Any]], name: str, contact_id: str | None) -> str | None:
    """ID des Eintrags mit diesem Namen; bei mehreren gleichen Namen zählt der ausgewählte."""
    same = [c["id"] for c in contacts if c["name"].casefold() == _text(name).casefold()]
    return contact_id if contact_id in same else next(iter(same), None)


def link_invoices(invoices: list[dict[str, Any]], contacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rechnungen ohne gültige Verknüpfung über den eindeutigen Namen zuordnen.

    Vor jeder Änderung am Adressbuch, damit sie eine Umbenennung des Kunden überstehen.
    """
    ids = {c["id"] for c in contacts}
    by_name: dict[str, list[str]] = {}
    for c in contacts:
        by_name.setdefault(c["name"].casefold(), []).append(c["id"])

    def link(invoice: dict[str, Any]) -> dict[str, Any]:
        found = by_name.get(invoice["guest"]["name"].casefold(), [])
        if invoice.get("contact_id") in ids or len(found) != 1:
            return invoice
        return {**invoice, "contact_id": found[0]}

    return [link(i) for i in invoices]


# ------------------------------------------------------------ Dateinamen

_UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


def file_name(invoice: dict[str, Any]) -> str:
    """yyyymmdd_Rechnung_<Nummer>_<Kunde>.pdf, ohne Zeichen, die Windows oder SMB ablehnen."""
    name = " ".join(_UNSAFE.sub(" ", invoice["guest"]["name"]).split())[:60].rstrip(" .")
    day = invoice["date"].replace("-", "")
    return f"{day}_Rechnung_{invoice['number']}{'_' + name if name else ''}.pdf"


def relative_path(invoice: dict[str, Any]) -> str:
    """Jahresordner und Dateiname für die Ablage in Home Assistant und im ZIP."""
    return f"{invoice['date'][:4]}/{file_name(invoice)}"


def export_path(invoice: dict[str, Any], folder: str) -> str:
    """Pfad auf der Freigabe: eingestellter Ordner mit eingesetztem Datum, dann der feste Dateiname."""
    year, month = invoice["date"][:4], invoice["date"][5:7]
    values = {"jahr": year, "monat": month, "quartal": f"Q{(int(month) - 1) // 3 + 1}"}
    resolved = re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], folder)
    return f"{resolved}/{file_name(invoice)}" if resolved else file_name(invoice)


# ------------------------------------------------------------ Export und Import

def export_all(store: dict[str, Any], logos: dict[str, str | None]) -> dict[str, Any]:
    """Alle Firmen mit Einstellungen, Adressbuch, Rechnungsdaten und Logo (Base64)."""
    return {"format": EXPORT_FORMAT, "version": EXPORT_VERSION, "companies": {
        cid: {"settings": c["settings"], "contacts": c["contacts"], "invoices": c["invoices"], "logo": logos.get(cid)}
        for cid, c in store["companies"].items()}}


def clean_invoice(raw: dict[str, Any], company_id: str) -> dict[str, Any]:
    """Rechnung aus einer Export-Datei prüfen. Beträge werden nicht neu berechnet: sie gelten wie ausgestellt."""
    try:
        inv = deepcopy(raw)
        if not isinstance(inv["id"], str) or not inv["id"]:
            raise InvoiceError("Rechnung ohne ID")
        inv["company_id"] = company_id
        inv["number"] = _int(inv["number"], "Rechnungsnummer", 1, MAX_NUMBER)
        _date(inv["date"], "Rechnungsdatum")
        inv["guest"] = {**dict.fromkeys(CONTACT_FIELDS, ""), **clean_contact(inv["guest"])}
        inv["sender"] = {k: _text(inv["sender"].get(k), 600 if k == "note" else 120) for k in SENDER_FIELDS}
        if "arrival" in inv:
            _date(inv["arrival"], "Anreise")
            _date(inv["departure"], "Abreise")
            _int(inv["nights"], "Nächte", 0, 1000)
            _int(inv["persons"], "Personen", 1, 99)
        else:
            _date(inv["service_date"], "Leistungsdatum")
        for line in inv["lines"]:
            if not isinstance(line["name"], str) or not isinstance(line["detail"], str):
                raise InvoiceError("Position ohne Bezeichnung")
            _int(line["vat"], "Steuersatz", 0, 99)
            for k in ("net", "tax", "gross"):
                _int(line[k], "Betrag", -MAX_CENTS, MAX_CENTS)
        inv["taxes"] = {str(_int(int(k), "Steuersatz", 0, 99)): _int(v, "Betrag", -MAX_CENTS, MAX_CENTS)
                        for k, v in inv["taxes"].items()}
        for k in ("net", "gross"):
            _int(inv[k], "Betrag", -MAX_CENTS * 1000, MAX_CENTS * 1000)
    except (AttributeError, KeyError, TypeError, ValueError) as err:
        if isinstance(err, InvoiceError):
            raise
        raise InvoiceError("Eine Rechnung in der Datei ist unvollständig") from err
    return inv


def import_all(store: dict[str, Any], raw: Any) -> tuple[dict[str, Any], dict[str, str | None]]:
    """Neuer Datenstand und die mitgelieferten Logos.

    Einstellungen werden ersetzt, Adressen und Rechnungen ergänzt, vorhandene Rechnungen bleiben.
    Neue Firmen aus der Datei werden angelegt.
    """
    if not isinstance(raw, dict) or raw.get("format") != EXPORT_FORMAT or raw.get("version") != EXPORT_VERSION:
        raise InvoiceError("Das ist keine Export-Datei dieser Integration")
    companies = dict(store["companies"])
    logos: dict[str, str | None] = {}
    try:
        incoming = raw["companies"].items()
        if not incoming:
            raise InvoiceError("Die Datei enthält keine Firmen")
        for cid, new in incoming:
            cid = _text(cid, 40)
            if not re.fullmatch(r"[A-Za-z0-9_-]+", cid):
                raise InvoiceError("Ungültige Firmen-ID in der Datei")
            old = companies.get(cid, {"invoices": [], "contacts": []})
            settings = clean_settings(new["settings"])
            contacts = {c["id"]: c for c in old["contacts"]}
            for c in new.get("contacts", []):
                contact = clean_contact(c)
                if any({k: o.get(k, "") for k in CONTACT_FIELDS} == contact for o in contacts.values()):
                    continue
                contact_id = _text(c.get("id"), 40) or uuid.uuid4().hex
                contacts[contact_id] = {"id": contact_id, **contact}
            invoices = list(old["invoices"])
            known = {i["id"]: i for i in invoices}
            for raw_invoice in new.get("invoices", []):
                inv = clean_invoice(raw_invoice, cid)
                if inv["id"] in known:
                    continue
                if any(i["number"] == inv["number"] for i in invoices):
                    raise InvoiceError(f"{settings['name']}: Die Rechnungsnummer {inv['number']} gibt es schon mit anderen Daten")
                invoices.append(inv)
                known[inv["id"]] = inv
            companies[cid] = {"settings": settings, "contacts": list(contacts.values()),
                              "invoices": link_invoices(invoices, list(contacts.values()))}
            if new.get("logo") is not None:
                logos[cid] = new["logo"] if isinstance(new["logo"], str) else None
    except (AttributeError, KeyError, TypeError) as err:
        raise InvoiceError("Die Datei ist unvollständig oder beschädigt") from err
    if len(companies) > MAX_COMPANIES:
        raise InvoiceError(f"Höchstens {MAX_COMPANIES} Firmen")
    return {**store, "companies": companies}, logos


# ------------------------------------------------------------ Berechnung

def _amounts(amount: int, vat: int, is_net: bool) -> tuple[int, int]:
    """(Netto, Steuer) – der eingegebene Betrag bleibt dabei auf den Cent genau."""
    return (amount, (amount * vat + 50) // 100) if is_net else split_gross(amount, vat)


def split_gross(gross: int, vat: int) -> tuple[int, int]:
    """Bruttobetrag in (Netto, Steuer) zerlegen, kaufmännisch gerundet."""
    net = (gross * 200 + (100 + vat)) // (2 * (100 + vat))
    return net, gross - net


def euro(cents: int) -> str:
    whole, part = divmod(abs(cents), 100)
    text = f"{whole:,}".replace(",", ".") + f",{part:02d}"
    return f"-{text}" if cents < 0 else text


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _detail(unit: str, count: int, nights: int, price: int, total: bool, is_net: bool) -> str:
    if unit == "pauschal":
        return ""
    parts = []
    if unit == "piece":
        parts.append(f"{count} Stück")
    if unit in PER_PERSON:
        parts.append(_plural(count, "Person", "Personen"))
    if unit in PER_NIGHT:
        parts.append(_plural(nights, "Nacht", "Nächte"))
    if not total:
        parts.append(f"{euro(price)} €{' netto' if is_net else ''}")
    return " × ".join(parts)


def _custom_line(item: dict[str, Any], rates: list[int]) -> dict[str, Any]:
    """Freie Position, Betrag wahlweise netto oder brutto."""
    name = _text(item.get("name"), 80)
    if not name:
        raise InvoiceError("Freie Position: Bezeichnung fehlt")
    vat = item.get("vat")
    if vat not in rates:
        raise InvoiceError(f"{name}: unbekannter Steuersatz")
    price = _cents(item.get("price"), name)
    if price == 0:
        raise InvoiceError(f"{name}: Betrag fehlt")
    net, tax = _amounts(price, vat, item.get("basis") == "net")
    return {"name": name, "detail": "", "vat": vat, "net": net, "tax": tax, "gross": net + tax}


def build_invoice(company_id: str, settings: dict[str, Any], draft: dict[str, Any], number: int) -> dict[str, Any]:
    """Fertige Rechnung berechnen. Absenderdaten werden mitgespeichert, damit sie unverändert bleibt."""
    guest = clean_contact(draft.get("guest") or {})
    rates = settings["vat_rates"]
    nights, persons = 0, None
    if settings["stay"]:
        arrival, departure = _date(draft.get("arrival"), "Anreise"), _date(draft.get("departure"), "Abreise")
        nights = (departure - arrival).days
        if not 1 <= nights <= 1000:
            raise InvoiceError("Die Abreise muss nach der Anreise liegen")
        persons = _int(draft.get("persons"), "Personen", 1, 99)
        period = {"arrival": arrival.isoformat(), "departure": departure.isoformat(),
                  "nights": nights, "persons": persons}
    else:
        period = {"service_date": _date(draft.get("service_date"), "Leistungsdatum").isoformat()}
    by_id = {p["id"]: p for p in settings["positions"]}

    lines = []
    for item in draft.get("items") or []:
        if item.get("custom"):
            lines.append(_custom_line(item, rates))
            continue
        pos = by_id.get(item.get("id"))
        if pos is None:
            raise InvoiceError("Eine gewählte Position gibt es nicht mehr. Bitte den Assistenten neu starten.")
        unit, total, is_net = pos["unit"], False, False
        count = 1
        if unit in PER_PERSON:
            # Darf vom Aufenthalt abweichen, z. B. Ortstaxe nur für Erwachsene
            count = _int(item.get("count", persons), f"{pos['name']} – Personen", 1, 999)
        elif unit == "piece":
            count = _int(item.get("count"), f"{pos['name']} – Anzahl", 1, 99_999)
        # Betrag und Steuersatz dürfen je Rechnung von der Vorlage abweichen
        vat = item.get("vat", pos["vat"])
        if vat not in rates:
            raise InvoiceError(f"{pos['name']}: unbekannter Steuersatz")
        price = pos["price"]
        if pos["variable"] or item.get("price") is not None:
            price = _cents(item.get("price"), pos["name"])
            if price == 0:
                raise InvoiceError(f"{pos['name']}: Betrag fehlt")
            total = bool(item.get("total"))
            is_net = item.get("basis") == "net" and vat > 0
        factor = {"pauschal": 1, "piece": count, "person": count, "night": nights, "person_night": count * nights}[unit]
        amount = price if total else price * factor
        if amount > MAX_CENTS:
            raise InvoiceError(f"{pos['name']}: Betrag zu hoch")
        net, tax = _amounts(amount, vat, is_net)
        lines.append({"name": pos["name"], "detail": _detail(unit, count, nights, price, total, is_net),
                      "vat": vat, "net": net, "tax": tax, "gross": net + tax, "last": pos["last"]})
    if not lines:
        raise InvoiceError("Mindestens eine Position auswählen")

    # Positionen wie Trinkgeld stehen immer am Schluss, auch nach freien Positionen
    lines = [{k: v for k, v in x.items() if k != "last"} for x in sorted(lines, key=lambda x: x.get("last", False))]
    taxes: dict[str, int] = {}
    for line in lines:
        if line["vat"]:
            taxes[str(line["vat"])] = taxes.get(str(line["vat"]), 0) + line["tax"]
    return {
        "company_id": company_id,
        "number": number,
        "date": _date(draft.get("date"), "Rechnungsdatum").isoformat(),
        "guest": guest,
        **period,
        "lines": lines, "taxes": taxes,
        "net": sum(x["net"] for x in lines), "gross": sum(x["gross"] for x in lines),
        "sender": deepcopy(settings["sender"]),
    }
