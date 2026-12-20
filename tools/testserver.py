"""Panel ohne Home Assistant ausprobieren: python testserver.py [Code-Ordner] [Export.json] -> http://localhost:8799

Daten bleiben im Speicher, PDFs, Logos und die Test-Freigabe »NAS« in einem temporären Ordner.
Home Assistant wird nicht berührt. Braucht fpdf2==2.9.0.
"""
import importlib, json, sys, tempfile, types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
CODE = sys.argv[1] if len(sys.argv) > 1 else str(BASE / "custom_components/invoice_generator")
sys.dont_write_bytecode = True
pkg = types.ModuleType("ig"); pkg.__path__ = [CODE]; sys.modules["ig"] = pkg
model, files_mod = importlib.import_module("ig.model"), importlib.import_module("ig.files")
TMP = Path(tempfile.mkdtemp(prefix="invoice_generator_"))
(TMP / "share" / "NAS").mkdir(parents=True)
files = files_mod.Files(TMP / "data", (TMP / "share",), require_mount=False)
st = model.empty_store()
if len(sys.argv) > 2:
    st, logos = model.import_all(st, json.load(open(sys.argv[2])))
    st = model.upgrade(st)
    for cid, logo in logos.items():
        files.set_logo(cid, logo)
print("Testordner:", TMP)


def state():
    return {"companies": {cid: {**c, "next_number": model.next_number(c), "has_logo": bool(files.logo_path(cid))}
                          for cid, c in st["companies"].items()}}


PAGE = """<!doctype html><meta name=viewport content="width=device-width"><style>html,body{margin:0;height:100%}</style><script type=module>
import "/panel.js"; const p=document.createElement("invoice-generator-panel"); if(innerWidth<800)p.narrow=true; document.body.append(p);
p.hass={callWS:async m=>{const r=await fetch("/ws",{method:"POST",body:JSON.stringify(m)});const j=await r.json();if(j.error)throw {message:j.error};return j.ok}}; window.p=p;
</script>"""


class H(BaseHTTPRequestHandler):
    def out(self, body, ctype):
        self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/panel.js":
            self.out(open(CODE + "/frontend/panel.js", "rb").read(), "text/javascript")
        elif self.path.endswith("/export"):
            self.out(json.dumps(model.export_all(st, {c: files.logo_b64(c) for c in st["companies"]})).encode(), "application/json")
        elif "/zip/" in self.path:
            import io, zipfile
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for i in st["companies"][self.path.split("/")[-1]]["invoices"]:
                    z.writestr(model.relative_path(i), files.read_pdf(i))
            self.out(b.getvalue(), "application/zip")
        elif "/pdf/" in self.path:
            iid = self.path.split("/")[-1]
            self.out(files.read_pdf(next(i for c in st["companies"].values() for i in c["invoices"] if i["id"] == iid)), "application/pdf")
        else:
            self.out(PAGE.encode(), "text/html; charset=utf-8")

    def do_POST(self):
        global st
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        t = q["type"].split("/")[-1]
        cid = q.get("company")
        C = st["companies"].get(cid)
        try:
            if cid is not None and C is None:
                raise model.InvoiceError("Diese Firma gibt es nicht mehr")
            if t == "get": r = state()
            elif t == "sign_path": r = {"path": q["path"]}
            elif t == "add_company": st, new = model.add_company(st, q); r = {"id": new, "state": state()}
            elif t == "delete_company": st = model.delete_company(st, cid); files.set_logo(cid, None); r = state()
            elif t == "save_settings": C["settings"] = model.clean_settings(q["settings"]); r = state()
            elif t == "logo": r = {"data": files.logo_b64(cid)}
            elif t == "set_logo": files.set_logo(cid, q["data"]); r = state()
            elif t == "delete": C["invoices"][:] = [i for i in C["invoices"] if i["id"] != q["invoice_id"]]; r = state()
            elif t == "import":
                st, logos = model.import_all(st, q["data"])
                for k, v in logos.items():
                    files.set_logo(k, v)
                r = state()
            elif t == "save_contact":
                C["invoices"] = model.link_invoices(C["invoices"], C["contacts"]); C["contacts"] = model.put_contact(C["contacts"], q["contact"], q["contact"].get("id")); r = state()
            elif t == "delete_contact": C["contacts"] = [c for c in C["contacts"] if c["id"] != q["contact_id"]]; r = state()
            elif t == "check_share": r = {"path": files.check_share(q["share"])}
            elif t == "archive": r = {"copied": files.export(C["settings"]["export"]["share"], next(i for i in C["invoices"] if i["id"] == q["invoice_id"]), C["settings"]["export"]["folder"])}
            elif t == "contacts_from_invoices":
                before = len(C["contacts"]); C["contacts"] = model.contacts_from_invoices(C["contacts"], C["invoices"])
                C["invoices"] = model.link_invoices(C["invoices"], C["contacts"]); r = {"added": len(C["contacts"]) - before, "state": state()}
            elif t == "export_missing": r = {"copied": files.export_missing(C["settings"]["export"]["share"], C["invoices"], C["settings"]["export"]["folder"])}
            else:
                r = model.build_invoice(cid, C["settings"], q["draft"], model.pick_number(C, q["draft"]))
                if t == "create":
                    import uuid
                    r["id"] = uuid.uuid4().hex
                    if C["settings"]["number_mode"] == "suggest" and r["number"] > model.next_number(C):
                        C["settings"]["start_number"] = r["number"] + 1
                    match = model.match_contact(C["contacts"], r["guest"]["name"], q["draft"].get("contact_id"))
                    known = next((c for c in C["contacts"] if c["id"] == match), {})
                    C["contacts"] = model.put_contact(C["contacts"], {**r["guest"], "email": r["guest"]["email"] or known.get("email", "")}, match)
                    r["contact_id"] = match or C["contacts"][-1]["id"]
                    files.write_pdf(r)
                    C["invoices"].append(r)
                    warning = None
                    if C["settings"]["export"]["share"]:
                        try:
                            files.export(C["settings"]["export"]["share"], r, C["settings"]["export"]["folder"])
                        except files_mod.ExportError as err:
                            warning = f"Die Rechnung ist gespeichert, aber nicht auf der Freigabe: {err}"
                    r = {"invoice": r, "warning": warning, "state": state()}
            o = {"ok": r}
        except model.InvoiceError as e:
            o = {"error": str(e)}
        self.out(json.dumps(o).encode(), "application/json")


ThreadingHTTPServer(("127.0.0.1", 8799), H).serve_forever()
