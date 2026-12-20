"""Aufruf: python tests/test_invoice.py [Ausgabe.pdf] – braucht nur fpdf2, kein Home Assistant."""

import base64
import importlib
import json
from pathlib import Path
import sys
import tempfile
import types

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("ig")
pkg.__path__ = [str(ROOT)]
sys.modules["ig"] = pkg
model, pdf = importlib.import_module("ig.model"), importlib.import_module("ig.pdf")
files_mod, legacy = importlib.import_module("ig.files"), importlib.import_module("ig.legacy")

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def fails(text, fn):
    try:
        fn()
    except model.InvoiceError as err:
        assert text in str(err), err
    else:
        raise AssertionError(f"kein Fehler: {text}")


def stay_settings():
    return model.clean_settings({**model.default_settings("Ferienwohnung", True), "start_number": 100, "positions": [
        {"id": "reinigung", "name": "Endreinigung", "unit": "pauschal", "price": 8000, "vat": 20, "preselected": True},
        {"id": "ortstaxe", "name": "Ortstaxe", "unit": "person", "price": 400, "vat": 0, "preselected": True},
        {"id": "nacht", "name": "Übernachtung", "unit": "night", "variable": True, "vat": 10, "preselected": True}]})


def draft(**over):
    return {"guest": {"salutation": "Herr", "name": "Max Mustermann", "street": "Musterweg 1", "city": "1010 Wien",
                      "country": "Österreich"}, "arrival": "2026-12-10", "departure": "2026-12-14", "persons": 3,
            "date": "2026-12-14", "items": [{"id": "reinigung"}, {"id": "ortstaxe"}, {"id": "nacht", "price": 12000}], **over}


# Firmen anlegen und löschen
store, cid = model.add_company(model.empty_store(), {"name": " Ferien  wohnung ", "stay": True})
assert store["companies"][cid]["settings"]["name"] == "Ferien wohnung" and store["companies"][cid]["settings"]["stay"]
fails("Namen", lambda: model.add_company(store, {"name": " "}))
assert model.delete_company(store, cid) == model.empty_store()
store["companies"][cid]["invoices"] = [{"number": 1}]
fails("mit Rechnungen", lambda: model.delete_company(store, cid))

# Berechnung mit Aufenthalt
s = stay_settings()
assert model.clean_settings(s) == s
company = {"settings": s, "invoices": [], "contacts": []}
assert model.next_number(company) == 100
inv = model.build_invoice("fw", s, draft(), 100)
assert inv["company_id"] == "fw" and inv["sender"] == s["sender"]
assert [x["gross"] for x in inv["lines"]] == [8000, 1200, 48000]
assert [(x["net"], x["tax"]) for x in inv["lines"]] == [(6667, 1333), (1200, 0), (43636, 4364)]
assert inv["gross"] == 57200 == inv["net"] + sum(inv["taxes"].values())
for gross in range(0, 5000):
    for vat in (0, 5, 7, 10, 13, 19, 20, 25):
        net, tax = model.split_gross(gross, vat)
        assert net + tax == gross and abs(net * (100 + vat) - gross * 100) * 2 <= 100 + vat
total = model.build_invoice("fw", s, draft(items=[{"id": "nacht", "price": 50000, "total": True}]), 1)
assert total["gross"] == 50000 and total["lines"][0]["detail"] == "4 Nächte"
assert model.build_invoice("fw", s, draft(items=[{"id": "ortstaxe", "count": 2}]), 1)["gross"] == 800
company["invoices"] = [{"number": 100}, {"number": 101}]
assert model.next_number(company) == 102
assert model.next_number({"settings": {**s, "start_number": 700}, "invoices": company["invoices"]}) == 700
fails("Betrag fehlt", lambda: model.build_invoice("fw", s, draft(items=[{"id": "nacht"}]), 1))
fails("Mindestens eine", lambda: model.build_invoice("fw", s, draft(items=[]), 1))
fails("Abreise", lambda: model.build_invoice("fw", s, draft(departure="2026-12-10"), 1))
fails("Anreise", lambda: model.build_invoice("fw", s, draft(arrival=""), 1))
fails("Name", lambda: model.build_invoice("fw", s, draft(guest={}), 1))
fails("Startnummer", lambda: model.clean_settings({**s, "start_number": None}))
fails("nur mit An- und Abreise", lambda: model.clean_settings({**s, "stay": False}))
fails("nicht eingestellt", lambda: model.clean_settings({**s, "vat_rates": [0, 20]}))
fails("Steuersatz", lambda: model.clean_settings({**s, "vat_rates": []}))
fails("Freigabename", lambda: model.clean_settings({**s, "export": {"share": "../etc"}}))
fails("Freigabename", lambda: model.clean_settings({**s, "export": {"share": "mit leer"}}))
assert model.clean_settings({**s, "export": {"share": "Rechnungen_2026"}})["export"]["share"] == "Rechnungen_2026"
assert model.clean_settings({**s, "vat_rates": [20, 10, 0, 10, 13]})["vat_rates"] == [0, 10, 13, 20]
assert pdf.render(inv)[:5] == b"%PDF-"

# Ohne Aufenthalt, eigene Steuersätze (z. B. Deutschland), Position »immer am Schluss«
r = model.clean_settings({**model.default_settings("Gasthaus"), "vat_rates": [0, 7, 19], "number_mode": "manual", "positions": [
    {"name": "Trinkgeld", "unit": "pauschal", "variable": True, "vat": 0, "last": True},
    {"name": "Speisen", "unit": "pauschal", "variable": True, "vat": 7},
    {"name": "Getränke", "unit": "pauschal", "variable": True, "vat": 19},
    {"name": "Menü", "unit": "piece", "variable": False, "price": 2550, "vat": 7}]})
ids = [p["id"] for p in r["positions"]]
bill = model.build_invoice("gh", r, {"guest": {"salutation": "Firma", "name": "Beispiel GmbH", "city": "12345 Musterstadt"},
                           "date": "2026-12-14", "service_date": "2026-12-12",
                           "items": [{"id": ids[0], "price": 500}, {"id": ids[1], "price": 4280}, {"id": ids[2], "price": 1190},
                                     {"custom": True, "name": "Raummiete", "basis": "net", "price": 10000, "vat": 19}]}, 4711)
assert [x["name"] for x in bill["lines"]] == ["Speisen", "Getränke", "Raummiete", "Trinkgeld"]
assert (bill["taxes"], bill["net"], bill["gross"]) == ({"7": 280, "19": 2090}, 15500, 17870)
menu = model.build_invoice("gh", r, {"guest": {"name": "X"}, "date": "2026-12-14", "service_date": "2026-12-12",
                           "items": [{"id": ids[3], "count": 12}]}, 1)
assert menu["gross"] == 30600 and menu["lines"][0]["detail"] == "12 Stück × 25,50 €"
fails("unbekannter Steuersatz", lambda: model.build_invoice("gh", r, {"guest": {"name": "X"}, "date": "2026-12-14",
      "service_date": "2026-12-12", "items": [{"custom": True, "name": "A", "price": 5, "vat": 10}]}, 1))
for item, text in (({"price": 100, "vat": 7}, "Bezeichnung"), ({"name": "A", "vat": 7}, "Betrag"),
                   ({"name": "A", "price": 0, "vat": 7}, "Betrag fehlt"), ({"name": "A", "price": 5, "vat": 8}, "Steuersatz")):
    fails(text, lambda: model._custom_line(item, r["vat_rates"]))

# Der eingegebene Betrag bleibt immer exakt, egal ob netto oder brutto
for vat in (0, 7, 10, 13, 19, 20):
    for amount in range(1, 3000):
        line = {"custom": True, "name": "A", "price": amount, "vat": vat}
        n, g = model._custom_line({**line, "basis": "net"}, [vat]), model._custom_line({**line, "basis": "gross"}, [vat])
        assert n["net"] == amount == g["gross"] and n["net"] + n["tax"] == n["gross"] and g["net"] + g["tax"] == g["gross"]
night = model.build_invoice("fw", s, draft(items=[{"id": "nacht", "price": 10001, "basis": "net"}]), 1)["lines"][0]
assert (night["net"], night["tax"], night["detail"]) == (40004, 4000, "4 Nächte × 100,01 € netto")
over = model.build_invoice("fw", s, draft(items=[{"id": "reinigung", "price": 100000, "basis": "net", "vat": 10}]), 1)["lines"][0]
assert (over["net"], over["tax"], over["gross"], over["vat"]) == (100000, 10000, 110000, 10)

# Dateinamen für Ablage und Freigabe
assert model.file_name(inv) == "20261214_Rechnung_100_Max Mustermann.pdf"
assert model.relative_path(bill) == "2026/20261214_Rechnung_4711_Beispiel GmbH.pdf"
odd = {**inv, "guest": {**inv["guest"], "name": 'A/B: "C" <D>?*.'}}
assert model.file_name(odd) == "20261214_Rechnung_100_A B C D.pdf"
assert model.file_name({**inv, "guest": {"name": "///"}}) == "20261214_Rechnung_100.pdf"

# Nummernvergabe: alte Einstellung manual_number wird übernommen, vorgeschlagene Nummern sind änderbar
assert r["number_mode"] == "manual" and "manual_number" not in r
assert model.clean_settings({**s, "number_mode": "x"})["number_mode"] == "auto"
old_store = {"companies": {"a": {"settings": {**{k: v for k, v in s.items() if k != "number_mode"}, "manual_number": True}, "invoices": [], "contacts": []}}}
assert model.upgrade(old_store)["companies"]["a"]["settings"]["number_mode"] == "manual" and model.upgrade(model.upgrade(old_store)) == model.upgrade(old_store)
sug = {"settings": {**s, "number_mode": "suggest"}, "invoices": [{"number": 100}]}
assert model.pick_number(sug, {}) == 101 and model.pick_number(sug, {"number": 150}) == 150
fails("gibt es schon", lambda: model.pick_number(sug, {"number": 100}))
assert model.pick_number({**sug, "settings": {**s, "number_mode": "auto"}}, {"number": 150}) == 101

# Empfänger ins Adressbuch, jeweils mit der jüngsten Adresse
recv = [{"date": "2026-01-01", "guest": {"name": "Anna", "city": "Alt"}}, {"date": "2026-02-01", "guest": {"name": "anna", "city": "Neu"}},
        {"date": "2026-01-05", "guest": {"name": "Bert"}}, {"date": "2026-01-06", "guest": {"name": "Carl"}}]
filled = model.contacts_from_invoices([{"id": "c", "name": "Carl"}], recv)
assert [(c["name"], c.get("city")) for c in filled] == [("Carl", None), ("anna", "Neu"), ("Bert", "")]

# Manuelle Nummern
till = {"settings": r, "invoices": [{"number": 500}]}
assert model.pick_number(till, {"number": 354999}) == 354999 and model.pick_number(till, {"number": 7}) == 7
fails("gibt es schon", lambda: model.pick_number(till, {"number": 500}))
fails("Rechnungsnummer", lambda: model.pick_number(till, {}))

# Adressbuch
book = model.put_contact([], {"name": " Anna  Müller "}, None)
assert book[0]["name"] == "Anna Müller" and model.match_contact(book, "anna müller", None) == book[0]["id"]
book2 = model.put_contact(book, {"name": "Anna Müller", "city": "Wien"}, book[0]["id"])
assert len(book2) == 1 and book2[0]["city"] == "Wien" and model.match_contact(book2, "Bert", book[0]["id"]) is None
fails("Name", lambda: model.put_contact(book, {"name": " "}, None))
old = [{"guest": {"name": "Anna"}}, {"guest": {"name": "Zwei"}}, {"guest": {"name": "Anna"}, "contact_id": "2"}]
people = [{"id": "1", "name": "anna"}, {"id": "2", "name": "Zwei"}, {"id": "3", "name": "zwei"}]
assert [i.get("contact_id") for i in model.link_invoices(old, people)] == ["1", None, "2"]

# Komplett-Export und Import, mit Rechnungen und Logo
max_book = model.put_contact([], {"name": "Max Mustermann"}, None)
full = {"companies": {"fw": {"settings": s, "contacts": max_book,
                             "invoices": [{**inv, "id": "a1", "contact_id": max_book[0]["id"]}]},
                      "gh": {"settings": r, "contacts": [], "invoices": [{**bill, "id": "b1"}]}}}
dump = json.loads(json.dumps(model.export_all(full, {"fw": "TE9HTw==", "gh": None})))
assert dump["companies"]["fw"]["invoices"][0]["id"] == "a1" and dump["companies"]["fw"]["logo"] == "TE9HTw=="
again, logos = model.import_all(full, dump)
assert again == full and logos == {"fw": "TE9HTw=="}
fresh, _ = model.import_all(model.empty_store(), dump)
assert fresh == full
clash = {"companies": {"fw": {**full["companies"]["fw"], "invoices": [{**inv, "id": "zz"}]}}}
fails("gibt es schon", lambda: model.import_all(clash, dump))
for bad, text in (([], "keine Export"), ({"format": "x"}, "keine Export"), ({**dump, "companies": {}}, "keine Firmen"),
                  ({**dump, "companies": {"fw": {}}}, "beschädigt"), ({**dump, "companies": {"fw": []}}, "beschädigt"),
                  ({**dump, "companies": {"../x": dump["companies"]["fw"]}}, "Firmen-ID"),
                  ({**dump, "companies": {"fw": {**dump["companies"]["fw"], "invoices": [{"id": "x"}]}}}, "unvollständig"),
                  ({**dump, "companies": {"fw": {"settings": {}}}}, "Namen")):
    fails(text, lambda: model.import_all(full, bad))

# Dateien: Logo, PDF-Ablage, Freigabe
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / "share" / "NAS").mkdir(parents=True)
    f = files_mod.Files(tmp / "data", (tmp / "share",), require_mount=False)
    fails("JPEG-Datei", lambda: f.set_logo("fw", base64.b64encode(b"GIF89a").decode()))
    fails("beschädigt", lambda: f.set_logo("fw", "kein base64!"))
    f.set_logo("fw", "data:image/png;base64," + base64.b64encode(PNG).decode())
    assert f.logo_path("fw").name == "fw.png" and f.logo_b64("fw") == base64.b64encode(PNG).decode()
    stored = {**inv, "id": "a1"}
    content = f.write_pdf(stored)
    assert (tmp / "data/fw/2026/20261214_Rechnung_100_Max Mustermann.pdf").read_bytes() == content
    assert f.export("NAS", stored) and not f.export("NAS", stored)
    assert (tmp / "share/NAS/2026/20261214_Rechnung_100_Max Mustermann.pdf").read_bytes() == content
    fails("nicht eingebunden", lambda: f.export("Fehlt", stored))
    fails("Kein Freigabename", lambda: f.export("", stored))
    assert not (tmp / "share" / "Fehlt").exists()
    assert f.check_share("NAS").endswith("NAS")
    assert f.export_missing("NAS", [stored, {**bill, "id": "b1"}]) == 1
    fails("nicht eingebunden", lambda: files_mod.Files(tmp / "data", (tmp / "share",)).share_root("NAS"))
    f.set_logo("fw", None)
    assert f.logo_path("fw") is None

# Übernahme aus der Vorgängerversion
with tempfile.TemporaryDirectory() as tmp:
    cfg = Path(tmp)
    old_settings = {"start_number": 626, "manual_number": False, "company": s["sender"],
                    "positions": [{**p, "vat": p["vat"]} for p in s["positions"] if p["id"] != "x"]}
    old_inv = {k: v for k, v in inv.items() if k not in ("company_id", "sender")} | {"id": "o1", "number": 626, "company": s["sender"]}
    v01 = {k: v for k, v in old_inv.items() if k != "area"} | {"id": "o0", "number": 625}
    old_tip = {"id": "trinkgeld", "name": "Trinkgeld", "unit": "pauschal", "variable": True, "price": None, "vat": 0, "preselected": False}
    old_data = {"areas": {
        "apartment": {"settings": old_settings, "invoices": [v01, {**old_inv, "area": "apartment"}], "contacts": []},
        "restaurant": {"settings": {"start_number": 1, "manual_number": True, "company": s["sender"], "positions": [old_tip, {**old_tip, "id": "3d34716e", "name": "Trinkgeld "}, {**old_tip, "id": "e", "name": "Essen"}]},
                       "invoices": [], "contacts": [{"id": "c", "name": "Test"}]}}}
    (cfg / ".storage").mkdir()
    (cfg / ".storage/apartment_rechnungen").write_text(json.dumps({"version": 3, "data": old_data}))
    (cfg / "apartment_rechnungen").mkdir()
    (cfg / "apartment_rechnungen/Rechnung_626.pdf").write_bytes(b"%PDF-alt")
    (cfg / "custom_components/apartment_rechnungen/assets").mkdir(parents=True)
    (cfg / "custom_components/apartment_rechnungen/assets/logo_restaurant.png").write_bytes(PNG)
    new = legacy.convert(legacy.load(cfg))
    apt, rest = new["companies"]["apartment"], new["companies"]["restaurant"]
    assert apt["settings"]["name"] == "Apartment" and apt["settings"]["stay"] and not rest["settings"]["stay"]
    assert [i["company_id"] for i in apt["invoices"]] == ["apartment", "apartment"] and model.next_number(apt) == 627
    assert apt["invoices"][1]["sender"] == s["sender"] and "company" not in apt["invoices"][1] and "area" not in apt["invoices"][1]
    assert [p["last"] for p in rest["settings"]["positions"]] == [True, True, False] and rest["settings"]["number_mode"] == "manual" and rest["contacts"][0]["name"] == "Test"
    assert [c["name"] for c in apt["contacts"]] == ["Max Mustermann"] and all(i["contact_id"] == apt["contacts"][0]["id"] for i in apt["invoices"])
    f = files_mod.Files(cfg / "invoice_generator")
    assert legacy.copy_files(cfg, new, f) == 1 and legacy.copy_files(cfg, new, f) == 0
    assert f.read_pdf(apt["invoices"][1]) == b"%PDF-alt" and f.logo_path("restaurant") and not f.logo_path("apartment")
    assert f.read_pdf(apt["invoices"][0])[:5] == b"%PDF-"
    assert (cfg / ".storage/apartment_rechnungen").exists() and (cfg / "apartment_rechnungen/Rechnung_626.pdf").exists()
    (cfg / ".storage/apartment_rechnungen").write_text(json.dumps({"version": 2, "data": {}}))
    try:
        legacy.load(cfg)
        raise AssertionError("Version 2 angenommen")
    except ValueError:
        pass

# Härtefall: viele Positionen, 4 Steuersätze, lange Namen, Hinweistext, osteuropäische Zeichen
many = {**s, "sender": {**s["sender"], "note": "Vielen Dank für Ihren Aufenthalt! " * 8},
        "positions": [{"id": f"p{i}", "name": f"Position {i} mit sehr langer Bezeichnung zum Testen", "unit": "person_night",
                       "variable": False, "price": 123456, "vat": s["vat_rates"][i % 4], "preselected": True} for i in range(30)]}
hard = model.build_invoice("fw", model.clean_settings(many), draft(guest={"name": "Łukasz Şahin-Dvořák Đorđević"},
                           items=[{"id": f"p{i}"} for i in range(30)]), 99999999)
# E-Mail: Adresse im Adressbuch und in der Rechnung, Vorlage in den Einstellungen
mailed = model.put_contact([], {"name": "Anna", "email": " anna@example.org "}, None)
assert mailed[0]["email"] == "anna@example.org"
fails("ungültig", lambda: model.put_contact([], {"name": "Anna", "email": "anna@"}, None))
fails("ungültig", lambda: model.put_contact([], {"name": "Anna", "email": "a@b.at, c@d.at"}, None))
assert model.put_contact([], {"name": "Anna"}, None)[0]["email"] == ""
assert model.build_invoice("fw", s, draft(guest={"name": "A", "email": "a@b.at"}), 5)["guest"]["email"] == "a@b.at"
assert s["mail"] == {"subject": "", "body": "", "method": "mailto", "download": True}
tpl = model.clean_settings({**s, "mail": {"subject": " Rechnung  {nummer} ", "body": "Hallo,  \r\n\r\n\r\n\nanbei {nummer}.\n", "method": "eml", "download": False}})["mail"]
assert tpl == {"subject": "Rechnung {nummer}", "body": "Hallo,\n\nanbei {nummer}.", "method": "eml", "download": False}, tpl
assert model.clean_mail({"method": "fax"})["method"] == "mailto"
no_mail = {"companies": {"a": {"settings": {k: v for k, v in s.items() if k != "mail"}, "invoices": [], "contacts": []}}}
assert model.upgrade(no_mail)["companies"]["a"]["settings"]["mail"]["download"] is True
v12 = {"companies": {"a": {"settings": {**s, "mail": {"subject": "X", "body": "", "download": False}}, "invoices": [], "contacts": []}}}
assert model.upgrade(v12)["companies"]["a"]["settings"]["mail"] == {"subject": "X", "body": "", "method": "mailto", "download": False}

# Ordner auf der Freigabe
assert s["export"] == {"share": "", "folder": "{jahr}"}
assert model.clean_folder(" Buchhaltung \\ {jahr} / Ausgang (Rechnungen) / ") == "Buchhaltung/{jahr}/Ausgang (Rechnungen)"
assert model.clean_folder("") == "" and model.clean_folder("Rechnungen Büro/{jahr}-{monat}") == "Rechnungen Büro/{jahr}-{monat}"
for bad, why in (("../x", "geht nicht"), ("a/./b", "geht nicht"), ("a/b:c", "geht nicht"), ("{tag}", "unbekannter Platzhalter"),
                 ("a/b/c/d/e/f/g", "6 Ebenen"), ("x.", "geht nicht"), ("{jahr", "geht nicht")):
    fails(why, lambda bad=bad: model.clean_folder(bad))
dated = {**inv, "date": "2026-08-03"}
assert model.export_path(dated, "Buchhaltung/{jahr}/{quartal}/{monat}") == f"Buchhaltung/2026/Q3/08/{model.file_name(dated)}"
assert model.export_path(dated, "") == model.file_name(dated)
assert model.export_path(dated, "{jahr}") == model.relative_path(dated)
v13 = {"companies": {"a": {"settings": {**s, "export": {"share": "NAS"}}, "invoices": [], "contacts": []}}}
assert model.upgrade(v13)["companies"]["a"]["settings"]["export"] == {"share": "NAS", "folder": "{jahr}"}
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "share" / "NAS").mkdir(parents=True)
    fs = files_mod.Files(root / "data", (root / "share",), require_mount=False)
    stored = {**dated, "id": "f1", "company_id": "fw"}
    fs.write_pdf(stored)
    assert fs.export("NAS", stored, "Buchhaltung/{jahr}") and (root / "share/NAS/Buchhaltung/2026" / model.file_name(dated)).is_file()
    assert not fs.export("NAS", stored, "Buchhaltung/{jahr}")
    assert fs.export_missing("NAS", [stored], "") == 1 and (root / "share/NAS" / model.file_name(dated)).is_file()

if len(sys.argv) > 1:
    Path(sys.argv[1]).write_bytes(pdf.render(inv))
    Path(sys.argv[1] + ".hard.pdf").write_bytes(pdf.render(hard))
    Path(sys.argv[1] + ".gasthaus.pdf").write_bytes(pdf.render(bill))
else:
    pdf.render(hard)
print("ok")
