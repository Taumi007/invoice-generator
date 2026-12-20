"""PDF-Layout der Rechnung. Läuft ohne Home Assistant."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fpdf import FPDF

from .model import euro

ASSETS = Path(__file__).parent / "assets"
MONTHS = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember")
BROWN, ORANGE, DARK_ORANGE = (71, 53, 48), (227, 112, 0), (170, 84, 0)
BLACK, STRIPE = (0, 0, 0), (248, 245, 239)
LEFT, RIGHT = 16.0, 194.0
WIDTH = RIGHT - LEFT
FOOTER_TOP = 238.0  # Beginn des Blocks mit Zahlungsdetails
PAGE_END = 280.0


def _long_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day}. {MONTHS[d.month - 1]} {d.year}"


def _short_date(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


class _Doc(FPDF):
    def __init__(self, inv: dict[str, Any], total_pages: int, logo: Path | None) -> None:
        super().__init__(format="A4")
        self.inv = inv
        self.total_pages = total_pages
        self.logo = logo
        self.set_auto_page_break(False)
        self.set_margins(LEFT, 10, 210 - RIGHT)
        self.c_margin = 0
        self.add_font("Carlito", "", ASSETS / "Carlito-Regular.ttf")
        self.add_font("Carlito", "B", ASSETS / "Carlito-Bold.ttf")
        self.set_title(f"Rechnung {inv['number']}")
        self.set_author(inv["sender"]["company"] or inv["sender"]["owner"])
        self.set_lang("de-AT")

    def footer(self) -> None:
        if self.total_pages > 1:
            self.put(LEFT, 286, WIDTH, f"Rechnung {self.inv['number']} – Seite {self.page_no()} von {self.total_pages}",
                     9, align="C")

    def put(self, x: float, y: float, w: float, text: str, size: float = 11, bold: bool = False,
            color: tuple[int, int, int] = BROWN, align: str = "L", h: float = 5.5) -> None:
        """Einzeiliger Text; zu lange Texte werden verkleinert statt abgeschnitten."""
        self.set_font("Carlito", "B" if bold else "", size)
        width = self.get_string_width(text)
        if width > w:
            self.set_font_size(max(size * w / width * 0.99, 5))
        self.set_text_color(*color)
        self.set_xy(x, y)
        self.cell(w, h, text, align=align)

    def rule(self, y: float, thick: float, color: tuple[int, int, int] = BROWN,
             x1: float = LEFT, x2: float = RIGHT) -> None:
        self.set_draw_color(*color)
        self.set_line_width(thick)
        self.line(x1, y, x2, y)


def _head(doc: _Doc) -> float:
    inv, co, guest = doc.inv, doc.inv["sender"], doc.inv["guest"]
    doc.put(LEFT, 22, 38, "RECHNUNG:", 20, True, BLACK, h=9)
    doc.put(LEFT + 40, 22, 50, str(inv["number"]), 20, True, ORANGE, h=9)
    if doc.logo:
        # Höchstens 63 × 25 mm, rechts oben
        doc.image(doc.logo, x=RIGHT - 63, y=10, w=63, h=25, keep_aspect_ratio=True)
    doc.rule(37, 1.4)

    doc.put(LEFT, 40, 80, _long_date(inv["date"]), 14, True, BLACK, h=7)
    if "arrival" in inv:
        doc.put(LEFT, 48, 85, f"Aufenthalt: {_short_date(inv['arrival'])} – {_short_date(inv['departure'])}", 11, color=BLACK)
        nights = f"{inv['nights']} {'Nacht' if inv['nights'] == 1 else 'Nächte'}"
        persons = f"{inv['persons']} {'Person' if inv['persons'] == 1 else 'Personen'}"
        doc.put(LEFT, 53.5, 85, f"{nights}, {persons}", 11, color=BLACK)
    else:
        doc.put(LEFT, 48, 85, f"Leistungsdatum: {_short_date(inv['service_date'])}", 11, color=BLACK)

    doc.put(LEFT + 88, 40, WIDTH - 88, co["owner"] or co["company"], 14, True, BLACK, "R", 7)
    y = 48.0
    for text in (co["street"], co["city"], co["country"]):
        if text:
            doc.put(LEFT + 88, y, WIDTH - 88, text, 12, color=BLACK, align="R")
            y += 5.5
    y = max(y, 59.5) + 1.5
    doc.rule(y, 0.3)

    y += 3
    doc.put(LEFT, y, 100, f"{guest['salutation'] or 'Rechnung an'}:", 14, True, h=7)
    y += 7.5
    for text in (guest["name"], guest["street"], guest["city"], guest["country"]):
        if text:
            doc.put(LEFT, y, WIDTH, text, 12)
            y += 5.6
    return y + 7


def _columns(inv: dict[str, Any]) -> tuple[list[int], list[tuple[str, float]]]:
    # Je verwendetem Steuersatz eine Spalte
    rates = sorted({line["vat"] for line in inv["lines"] if line["vat"]})
    w = 26.0 if len(rates) <= 2 else 23.0 if len(rates) == 3 else 20.0
    numeric = [("NETTO", w)] + [(f"{r}% MwSt.", w) for r in rates] + [("GESAMT", w + 2)]
    return rates, [("BESCHREIBUNG", WIDTH - sum(x[1] for x in numeric))] + numeric


def _table_head(doc: _Doc, y: float, cols: list[tuple[str, float]]) -> float:
    x = LEFT
    for i, (name, w) in enumerate(cols):
        doc.put(x, y, w, name, 12, True, DARK_ORANGE, "R" if i else "L", 6)
        x += w
    doc.rule(y + 7, 0.4, BLACK)
    return y + 7.2


def _table(doc: _Doc, y: float) -> float:
    rates, cols = _columns(doc.inv)
    y = _table_head(doc, y, cols)
    for n, line in enumerate(doc.inv["lines"]):
        height = 11.5 if line["detail"] else 7.5
        if y + height > PAGE_END:
            doc.add_page()
            y = _table_head(doc, 20, cols)
        if n % 2 == 0:
            doc.set_fill_color(*STRIPE)
            doc.rect(LEFT, y, WIDTH, height, style="F")
        doc.put(LEFT + 1, y + 1, cols[0][1] - 3, line["name"], 12, True)
        if line["detail"]:
            doc.put(LEFT + 1, y + 5.9, cols[0][1] - 3, line["detail"], 9.5, h=4.5)
        values = [euro(line["net"])] + [euro(line["tax"]) if line["vat"] == r else "" for r in rates] + [euro(line["gross"])]
        x = LEFT + cols[0][1]
        for i, (text, (_, w)) in enumerate(zip(values, cols[1:], strict=True)):
            last = i == len(values) - 1
            doc.put(x, y + 1, w - (1 if last else 0), text, 12, last, align="R")
            x += w
        y += height
    doc.rule(y + 0.2, 0.4, BLACK)
    return y


def _totals(doc: _Doc, y: float) -> None:
    inv = doc.inv
    rows = [("Netto", inv["net"])] + [(f"{r}% MwSt.", inv["taxes"][r]) for r in sorted(inv["taxes"], key=int)]
    note = inv["sender"]["note"]
    doc.set_font("Carlito", "", 10)
    note_lines = doc.multi_cell(WIDTH, 4.8, note, dry_run=True, output="LINES") if note else []
    block = len(rows) * 5.5 + 16 + (len(note_lines) * 4.8 + 4 if note_lines else 0)
    if y + 5 + block > FOOTER_TOP:
        doc.add_page()
        y = 20
    # Wie in der Vorlage unten über den Zahlungsdetails
    y = FOOTER_TOP - block
    if note_lines:
        doc.set_font("Carlito", "", 10)
        doc.set_text_color(*BROWN)
        doc.set_xy(LEFT, y)
        doc.multi_cell(WIDTH, 4.8, note, align="L")
        y += len(note_lines) * 4.8 + 4
    for label, value in rows:
        doc.put(RIGHT - 80, y, 40, label, 11, align="R")
        doc.put(RIGHT - 38, y, 37, euro(value), 11, align="R")
        y += 5.5
    doc.rule(y + 0.8, 0.2, (127, 127, 127))
    doc.put(RIGHT - 95, y + 2, 45, "GESAMT", 16, True, ORANGE, "R", 8)
    doc.put(RIGHT - 48, y + 2, 47, f"{euro(inv['gross'])} EUR", 16, True, ORANGE, "R", 8)
    doc.rule(y + 11.5, 1.2)


def _footer(doc: _Doc) -> None:
    inv, co = doc.inv, doc.inv["sender"]
    y = FOOTER_TOP + 3
    left = [("BANK:", co["bank"]), ("KONTONUMMER:", co["iban"]), ("SWIFT/BIC:", co["bic"]),
            ("UID-NR:", co["uid"]), ("ZAHLUNGSREFERENZ:", str(inv["number"]))]
    right = [("FIRMENNAME:", co["company"]), ("TELEFON:", co["phone"]), ("WEBSITE:", co["website"]),
             ("EMAIL:", co["email"])]
    for x, label_w, value_w, align, rows, title in ((LEFT, 40, 52, "L", left, "ZAHLUNGSDETAILS:"),
                                                    (LEFT + 100, 28, WIDTH - 128, "R", right, "WEITERE INFORMATIONEN")):
        # Überschrift nur, wenn darunter etwas steht (die Zahlungsreferenz allein zählt mit)
        if any(value for _, value in rows):
            doc.put(x if align == "L" else LEFT + 96, y, 90 if align == "L" else WIDTH - 96, title, 13, True, DARK_ORANGE, align, 6)
        yy = y + 8
        for label, value in rows:
            if value:
                doc.put(x, yy, label_w, label, 11)
                doc.put(x + label_w, yy, value_w, value, 11, align=align)
                yy += 5.5


def _build(inv: dict[str, Any], total_pages: int, logo: Path | None) -> _Doc:
    doc = _Doc(inv, total_pages, logo)
    doc.add_page()
    _totals(doc, _table(doc, _head(doc)))
    _footer(doc)
    return doc


def render(inv: dict[str, Any], logo: Path | None = None) -> bytes:
    doc = _build(inv, 1, logo)
    if doc.pages_count > 1:  # zweiter Durchlauf, jetzt mit bekannter Seitenzahl
        doc = _build(inv, doc.pages_count, logo)
    return bytes(doc.output())
