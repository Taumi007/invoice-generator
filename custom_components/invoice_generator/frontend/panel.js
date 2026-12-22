// Rechnungen-Panel: Firmen, Liste, Assistent, Adressbuch, Einstellungen
const D = "invoice_generator";
const UNITS = { pauschal: "Pauschal", piece: "pro Stück", person: "pro Person", night: "pro Nacht", person_night: "pro Person und Nacht" };
const perPerson = (p) => p.unit.startsWith("person");
const perNight = (p) => p.unit.endsWith("night");
const counted = (p) => perPerson(p) || p.unit === "piece";
const ADDRESS = ["salutation", "name", "street", "city", "country", "email"];
const byName = (a, b) => a.name.localeCompare(b.name, "de");
const sameName = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();
const SALUTATIONS = ["", "Herr", "Frau", "Familie", "Firma"];
const SENDER = [
  ["owner", "Name (oben rechts)"], ["street", "Straße"], ["city", "PLZ und Ort"], ["country", "Land"],
  ["company", "Firmenname"], ["uid", "UID-Nummer"], ["phone", "Telefon"], ["email", "E-Mail"], ["website", "Website"],
  ["bank", "Bank"], ["iban", "IBAN"], ["bic", "SWIFT/BIC"],
];

/** Wie model.export_path: Ordner auf der Freigabe mit Platzhaltern aus dem Rechnungsdatum */
function exportPath(inv, folder) {
  const [year, month] = inv.date.split("-");
  const values = { jahr: year, monat: month, quartal: `Q${Math.floor((Number(month) - 1) / 3) + 1}` };
  const dir = folder.replace(/\\/g, "/").split("/").map((p) => p.trim()).filter(Boolean).join("/").replace(/\{(\w+)\}/g, (m, k) => values[k] ?? m);
  return dir ? `${dir}/${fileName(inv)}` : fileName(inv);
}

/** Wie model.file_name: yyyymmdd_Rechnung_<Nummer>_<Kunde>.pdf */
function fileName(inv) {
  const name = inv.guest.name.replace(/[\x00-\x1f<>:"/\\|?*]/g, " ").split(/\s+/).filter(Boolean).join(" ").slice(0, 60).replace(/[ .]+$/, "");
  return `${inv.date.replaceAll("-", "")}_Rechnung_${inv.number}${name ? `_${name}` : ""}.pdf`;
}

const nf = new Intl.NumberFormat("de-AT", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: true });
const money = (c) => nf.format((c || 0) / 100).replace(/\s/g, ".");
const eur = (c) => `${money(c)} €`;
const plain = (c) => (c == null ? "" : (c / 100).toFixed(2).replace(".", ","));
const day = (iso) => (iso ? iso.split("-").reverse().join(".") : "");
const nightsWord = (n) => `${n} ${n === 1 ? "Nacht" : "Nächte"}`;
const personsWord = (n) => `${n} ${n === 1 ? "Person" : "Personen"}`;

/** "1.234,50", "80", "80.5" → Cent; sonst null */
function cents(text) {
  let s = String(text ?? "").replace(/[€\s]/g, "");
  if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, "");
  return /^\d+(\.\d{1,2})?$/.test(s) ? Math.round(Number(s) * 100) : null;
}
/** Platzhalter der E-Mail-Vorlage; Werte kommen aus der Rechnung */
const MAIL_FIELDS = [
  ["nummer", "Rechnungsnummer"], ["datum", "Rechnungsdatum"], ["betrag", "Gesamtbetrag"],
  ["name", "Empfänger"], ["zeitraum", "Aufenthalt bzw. Leistungsdatum"], ["absender", "Firmenname aus den Angaben auf der Rechnung"],
];
function mailText(template, inv) {
  const values = {
    nummer: inv.number, datum: day(inv.date), betrag: eur(inv.gross), name: inv.guest.name,
    zeitraum: inv.arrival ? `${day(inv.arrival)} – ${day(inv.departure)}` : day(inv.service_date),
    absender: inv.sender.company || inv.sender.owner,
  };
  return template.replace(/\{(\w+)\}/g, (m, k) => (k in values ? String(values[k]) : m));
}
/** mailto-Link; Zeilenumbrüche als CRLF, damit Outlook sie übernimmt */
function mailto(to, subject, body) {
  const enc = (t) => encodeURIComponent(t.replace(/\r?\n/g, "\r\n"));
  return `mailto:${to}?subject=${enc(subject)}${body ? `&body=${enc(body)}` : ""}`;
}
/** UTF-8-Text als Base64 */
function b64(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
const wrap76 = (t) => t.match(/.{1,76}/g)?.join("\r\n") || "";
const headerWord = (t) => (/^[\x20-\x7e]*$/.test(t) ? t : `=?UTF-8?B?${b64(t)}?=`);
const escapeHtml = (t) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** E-Mail-Entwurf (.eml) mit PDF im Anhang. X-Unsent lässt Outlook ihn als neue, noch nicht gesendete Mail öffnen. */
function emlDraft({ to, subject, body, pdf, name }) {
  const mixed = `=_ig_mixed_${Math.random().toString(36).slice(2)}`, alt = `=_ig_alt_${Math.random().toString(36).slice(2)}`;
  const html = `<html><head><meta charset="utf-8"></head><body><div style="font-family:Calibri,Arial,sans-serif;font-size:11pt">${escapeHtml(body).replace(/\n/g, "<br>\r\n")}</div></body></html>`;
  return [
    to ? `To: ${to}` : null,
    `Subject: ${headerWord(subject)}`,
    "X-Unsent: 1",
    "MIME-Version: 1.0",
    `Content-Type: multipart/mixed; boundary="${mixed}"`,
    "",
    `--${mixed}`,
    `Content-Type: multipart/alternative; boundary="${alt}"`,
    "",
    `--${alt}`,
    "Content-Type: text/plain; charset=UTF-8",
    "Content-Transfer-Encoding: base64",
    "",
    wrap76(b64(body.replace(/\r?\n/g, "\r\n"))),
    `--${alt}`,
    "Content-Type: text/html; charset=UTF-8",
    "Content-Transfer-Encoding: base64",
    "",
    wrap76(b64(html)),
    `--${alt}--`,
    "",
    `--${mixed}`,
    `Content-Type: application/pdf; name="${headerWord(name)}"`,
    "Content-Transfer-Encoding: base64",
    `Content-Disposition: attachment; filename="${headerWord(name)}"`,
    "",
    wrap76(pdf),
    `--${mixed}--`,
    "",
  ].filter((l) => l !== false && l !== null && l !== undefined).join("\r\n");
}

const validEmail = (t) => !t || /^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$/.test(t);

const whole = (text) => (/^\d+$/.test(String(text).trim()) ? Number(text) : null);

/** Wie in model.py: eingegebener Betrag bleibt genau, der andere wird gerundet */
function amounts(amount, vat, basis) {
  if (basis === "net") return { net: amount, gross: amount + Math.floor((amount * vat + 50) / 100) };
  const d = 100 + vat;
  return { net: Math.floor((amount * 200 + d) / (2 * d)), gross: amount };
}

const utc = (iso) => Date.parse(`${iso}T00:00:00Z`);
const addDays = (iso, n) => new Date(utc(iso) + n * 864e5).toISOString().slice(0, 10);
const nightsOf = (a, b) => (a && b ? Math.round((utc(b) - utc(a)) / 864e5) : 0);
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };

function h(tag, attrs, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...children.flat(Infinity).filter((c) => c != null && c !== false).map((c) => (c instanceof Node ? c : String(c))));
  return e;
}
const icon = (name) => h("ha-icon", { icon: `mdi:${name}` });
const field = (label, input, cls = "") => h("label", { class: `field ${cls}` }, h("span", {}, label), input);
const select = (options, value, onchange) =>
  h("select", { onchange: (e) => onchange(e.target.value) },
    options.map(([v, text]) => h("option", { value: v, selected: String(v) === String(value) }, text)));

class InvoiceGeneratorPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.tab = "list";
    try { this.cid = localStorage.getItem(`${D}_company`); } catch { /* ohne Speicher geht es auch */ }
  }

  /** Daten der gewählten Firma */
  get cur() { return this.data.companies[this.cid]; }
  get name() { return this.cur.settings.name; }
  get stay() { return this.cur.settings.stay; }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }
  set narrow(v) { this.toggleAttribute("narrow", !!v); }
  set panel(_) {}
  set route(_) {}

  async _ws(type, data = {}) { return this._hass.callWS({ type: `${D}/${type}`, ...data }); }

  async _load() {
    try {
      this._setData(await this._ws("get"));
      this.error = "";
    } catch (e) { this.error = e.message || String(e); }
    this._render();
  }

  /** Neuer Datenstand vom Server; gibt es die gewählte Firma nicht mehr, gilt die erste */
  _setData(data) {
    this.data = data;
    if (!this.data.companies[this.cid]) this.cid = Object.keys(this.data.companies)[0] || null;
  }

  /** Aktion ausführen, dabei Knopf sperren und Fehler anzeigen */
  async _run(button, fn) {
    if (button.disabled) return;
    button.disabled = true;
    this._showError("");
    try { await fn(); } catch (e) { this._showError(e.message || String(e)); }
    button.disabled = false;
  }
  _showError(text) {
    this.error = text;
    const box = this.shadowRoot.querySelector(".error");
    if (!box) return;
    box.textContent = text;
    box.hidden = !text;
    if (text) box.scrollIntoView({ block: "nearest" });
  }

  _go(tab, cid = this.cid) {
    if (this.tab === "settings" && this.dirty && !confirm("Nicht gespeicherte Einstellungen verwerfen?")) return;
    if (cid !== this.cid) {
      this.cid = cid;
      try { localStorage.setItem(`${D}_company`, cid); } catch { /* ohne Speicher geht es auch */ }
    }
    this.tab = tab;
    this.error = "";
    this.dirty = false;
    this.form = null;
    this.contact = null;
    this.openContact = null;
    this.openInvoice = null;
    this._render();
  }

  _render() {
    const tabs = this.data && !this.cid ? [] : [["list", "Rechnungen"], ["contacts", "Adressbuch"], ["settings", "Einstellungen"]];
    const none = this.data && !this.cid;
    const tab = none ? "new_company" : this.tab;
    const body = !this.data ? h("p", { class: "muted" }, this.error ? "" : "Lädt …")
      : { list: () => this._list(), wizard: () => this._wizard(), done: () => this._done(), contacts: () => this._contacts(), settings: () => this._settings(), new_company: () => this._newCompany() }[tab]();
    const active = ["settings", "contacts"].includes(tab) ? tab : "list";
    // Im Assistenten ist die Firma fest, damit nichts im falschen Nummernkreis landet
    const companies = this.data && !none && (active === tab || tab === "new_company"
      ? h("div", { class: "areas", role: "group", "aria-label": "Firma" },
          Object.entries(this.data.companies).map(([id, c]) => {
            const on = id === this.cid && tab !== "new_company";
            return h("button", { class: on ? "active" : "", "aria-pressed": String(on), onclick: () => !on && this._go(active, id) }, c.settings.name);
          }),
          h("button", { class: `add-company${tab === "new_company" ? " active" : ""}`, title: "Firma hinzufügen", onclick: () => this._go("new_company") }, icon("plus")))
      : h("div", { class: "areaname" }, this.name));
    this.shadowRoot.replaceChildren(
      h("style", {}, STYLE),
      h("header", {},
        h("button", { class: "icon menu", title: "Menü", onclick: () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })) }, icon("menu")),
        h("nav", {}, tabs.map(([id, name]) => h("button", { class: id === active ? "active" : "", onclick: () => this._go(id) }, name)))),
      h("main", {}, companies || "", h("div", { class: "error", role: "alert", hidden: !this.error }, this.error || ""), body));
  }

  // ------------------------------------------------------------ Liste
  _list() {
    const open = this.cur.invoices.find((i) => i.id === this.openInvoice);
    if (open) return this._invoiceView(open);
    return h("div", {},
      h("div", { class: "bar" },
        h("button", { class: "primary big", onclick: () => this._startWizard() }, icon("plus"), "Neue Rechnung"),
        this.cur.settings.number_mode !== "manual" && h("span", { class: "muted" }, `Nächste Nummer: ${this.cur.next_number}`),
        h("span", { class: "grow" }),
        this.cur.invoices.length > 0 && h("button", { title: `Alle Rechnungen ${this.name} als ZIP`, onclick: (e) => this._run(e.currentTarget, () => this._download(`zip/${this.cid}`)) }, icon("folder-zip-outline"), "Alle als ZIP")),
      this._finder("invoices", {
        items: this.cur.invoices,
        text: (i) => [i.number, ...ADDRESS.map((k) => i.guest[k]), day(i.date), money(i.gross), ...i.lines.map((l) => l.name)].join(" "),
        sorts: {
          new: ["Zuletzt erstellt", null], // Reihenfolge der Erstellung, neueste oben
          date_desc: ["Datum, neueste zuerst", (a, b) => b.date.localeCompare(a.date)],
          date_asc: ["Datum, älteste zuerst", (a, b) => a.date.localeCompare(b.date)],
          nr_desc: ["Nummer, absteigend", (a, b) => b.number - a.number],
          nr_asc: ["Nummer, aufsteigend", (a, b) => a.number - b.number],
          name: ["Name A–Z", (a, b) => byName(a.guest, b.guest)],
          sum: ["Betrag, höchster zuerst", (a, b) => b.gross - a.gross],
        },
        row: (i) => this._invoiceRow(i, true),
        empty: "Noch keine Rechnungen. Mit »Neue Rechnung« startet der Assistent.",
      }));
  }

  _invoiceRow(inv, deletable) {
    return h("div", { class: "row" },
      h("button", { class: "main", title: "Details anzeigen", onclick: () => { this.openInvoice = inv.id; this._render(); this.shadowRoot.querySelector("main").scrollTop = 0; } },
        h("div", { class: "nr" }, String(inv.number)),
        h("div", { class: "grow" },
          h("div", {}, inv.guest.name),
          h("div", { class: "muted small" }, inv.arrival ? `${day(inv.date)} · ${day(inv.arrival)} – ${day(inv.departure)}` : day(inv.date))),
        h("div", { class: "sum" }, eur(inv.gross))),
      h("div", { class: "actions" },
        h("button", { class: "icon", title: "PDF öffnen", onclick: (e) => this._run(e.currentTarget, () => this._open(inv, false)) }, icon("file-pdf-box")),
        this._menu(inv, deletable && this._deletable(inv))));
  }

  _deletable(inv) { return this.cur.settings.number_mode === "manual" || inv === this.cur.invoices.at(-1); }

  /** Dreipunkt-Menü einer Rechnung: Herunterladen, auf der Freigabe archivieren, Löschen */
  _menu(inv, deletable, after) {
    const items = [
      ["download", "PDF herunterladen", (b) => this._run(b, () => this._open(inv, true))],
      ["email-outline", "Per E-Mail senden", (b) => this._run(b, () => this._mail(inv))],
      ["nas", "Auf NAS archivieren", (b) => this._run(b, () => this._archive(inv))],
      deletable && ["delete-outline", "Löschen", async (b) => { if (await this._delete(b, inv)) after?.(); }, "danger"],
    ].filter(Boolean);
    const list = h("div", { class: "menu-list", role: "menu", hidden: true },
      items.map(([ic, text, fn, cls]) => h("button", { role: "menuitem", class: cls || "", onclick: (e) => { close(); fn(button); e.stopPropagation(); } }, icon(ic), text)));
    const close = () => { list.hidden = true; document.removeEventListener("click", outside, true); };
    const outside = (e) => { if (!e.composedPath().includes(wrap)) close(); };
    const button = h("button", { class: "icon", title: "Weitere Aktionen", "aria-haspopup": "menu", onclick: () => {
      if (!list.hidden) return close();
      this.shadowRoot.querySelectorAll(".menu-list").forEach((m) => { m.hidden = true; });
      list.hidden = false;
      document.addEventListener("click", outside, true);
    } }, icon("dots-vertical"));
    const wrap = h("div", { class: "menu-wrap", onkeydown: (e) => { if (e.key === "Escape") { close(); button.focus(); } } }, button, list);
    return wrap;
  }

  /** E-Mail im Standard-Mailprogramm öffnen (z. B. Outlook). Anhängen kann ein mailto-Link nicht, deshalb auf Wunsch das PDF dazu herunterladen. */
  async _mail(inv) {
    const m = this.cur.settings.mail;
    const to = this._emailOf(inv);
    const subject = mailText(m.subject || "Rechnung {nummer}", inv), body = mailText(m.body, inv);
    if (m.method === "eml") {
      const resp = await fetch(await this._signed(inv));
      if (!resp.ok) throw new Error("PDF konnte nicht geladen werden");
      const blob = await resp.blob();
      const pdf = await new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.onerror = fail; r.readAsDataURL(blob); });
      const url = URL.createObjectURL(new Blob([emlDraft({ to, subject, body, pdf, name: fileName(inv) })], { type: "message/rfc822" }));
      // Dateiname nur aus ASCII-Zeichen: Umlaute im download-Attribut übernimmt nicht jeder Browser
      const ascii = fileName(inv).replace(/\.pdf$/, ".eml").replace(/[äöüÄÖÜß]/g, (c) => ({ ä: "ae", ö: "oe", ü: "ue", Ä: "Ae", Ö: "Oe", Ü: "Ue", ß: "ss" })[c])
        .normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^\x20-\x7e]/g, "_");
      const a = h("a", { href: url, download: ascii });
      this.shadowRoot.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      this._toast("E-Mail-Entwurf mit PDF ist heruntergeladen. Datei öffnen, dann geht er in Outlook auf.");
      return;
    }
    if (m.download) await this._open(inv, true);
    const a = h("a", { href: mailto(to, subject, body) });
    this.shadowRoot.append(a);
    a.click();
    a.remove();
    if (m.download) this._toast(`${fileName(inv)} ist heruntergeladen. Bitte in der E-Mail anhängen.`);
  }
  _emailOf(inv) { return inv.guest.email || this.cur.contacts.find((c) => c.id === inv.contact_id)?.email || ""; }

  async _archive(inv) {
    if (!this.cur.settings.export.share) throw new Error("Keine Netzwerkfreigabe eingestellt. Bitte in den Einstellungen unter »Export auf Netzwerkfreigabe« eintragen.");
    const { copied } = await this._ws("archive", { company: this.cid, invoice_id: inv.id });
    this._toast(copied ? `Rechnung ${inv.number} liegt jetzt auf der Freigabe.` : `Rechnung ${inv.number} lag schon auf der Freigabe.`);
  }

  _toast(text) {
    const t = h("div", { class: "toast", role: "status" }, text);
    this.shadowRoot.append(t);
    setTimeout(() => t.remove(), 3500);
  }

  /** Suchfeld, Sortierung und Liste; alle Suchwörter müssen vorkommen. Die Auswahl bleibt je Firma erhalten. */
  _finder(kind, { items, text, sorts, row, empty }) {
    if (!items.length) return h("section", { class: "card empty" }, empty);
    this.find ??= {};
    const f = (this.find[`${kind}_${this.cid}`] ??= { q: "", sort: Object.keys(sorts)[0] });
    const list = h("div", {});
    const fill = () => {
      const words = f.q.toLowerCase().split(/\s+/).filter(Boolean);
      const hits = [...items].reverse().filter((i) => { const t = text(i).toLowerCase(); return words.every((x) => t.includes(x)); });
      if (sorts[f.sort][1]) hits.sort(sorts[f.sort][1]);
      list.replaceChildren(hits.length ? h("section", { class: "card rows" }, hits.map(row)) : h("section", { class: "card empty" }, "Nichts gefunden."));
    };
    fill();
    return h("div", {},
      h("div", { class: "finder" },
        h("input", { type: "search", placeholder: "Suchen", "aria-label": "Suchen", value: f.q, oninput: (e) => { f.q = e.target.value; fill(); } }),
        h("div", {}, select(Object.entries(sorts).map(([k, [name]]) => [k, name]), f.sort, (v) => { f.sort = v; fill(); }))),
      list);
  }

  async _download(path) {
    const { path: href } = await this._hass.callWS({ type: "auth/sign_path", path: `/api/${D}/${path}`, expires: 300 });
    const a = h("a", { href, download: "", target: "_blank", rel: "noreferrer" });
    this.shadowRoot.append(a);
    a.click();
    a.remove();
  }

  async _delete(button, inv) {
    if (!confirm(`${this.name}: Rechnung ${inv.number} (${inv.guest.name}) endgültig löschen?\n\nDie Nummer wird danach wieder frei. Nur löschen, wenn die Rechnung noch nicht verschickt ist. Eine Kopie auf der Netzwerkfreigabe bleibt erhalten.`)) return;
    let ok = false;
    await this._run(button, async () => { this._setData(await this._ws("delete", { company: this.cid, invoice_id: inv.id })); ok = true; });
    this._render();
    return ok;
  }

  async _signed(inv) {
    return (await this._hass.callWS({ type: "auth/sign_path", path: `/api/${D}/pdf/${inv.id}`, expires: 300 })).path;
  }
  async _open(inv, download) {
    const a = h("a", { href: await this._signed(inv), target: "_blank", rel: "noreferrer" });
    if (download) a.download = fileName(inv);
    this.shadowRoot.append(a);
    a.click();
    a.remove();
  }
  async _share(inv) {
    const resp = await fetch(await this._signed(inv));
    if (!resp.ok) throw new Error("PDF konnte nicht geladen werden");
    const file = new File([await resp.blob()], fileName(inv), { type: "application/pdf" });
    try { await navigator.share({ files: [file], title: `Rechnung ${inv.number}` }); } catch (e) { if (e.name !== "AbortError") throw e; }
  }

  // ------------------------------------------------------------ Assistent
  _startWizard() {
    this.draft = {
      step: 0, arrival: "", departure: "", date: today(), service_date: today(), persons: "2",
      number: this.cur.settings.number_mode === "suggest" ? String(this.cur.next_number) : "", contact_id: null,
      guest: { salutation: "", name: "", street: "", city: "", country: "", email: "" },
      items: this.cur.settings.positions.map((p) => ({ id: p.id, on: p.preselected, price: p.variable ? "" : plain(p.price), basis: "gross", vat: p.vat, total: false, count: p.unit === "piece" ? "1" : null })),
      custom: [],
    };
    this._go("wizard");
  }

  _wizard() {
    const d = this.draft;
    const steps = [this.stay ? "Gast & Aufenthalt" : "Empfänger", "Positionen", "Kontrolle"];
    return h("div", { class: "wizard" },
      h("ol", { class: "steps" }, steps.map((s, i) => h("li", { class: i === d.step ? "now" : i < d.step ? "past" : "" }, h("b", {}, String(i + 1)), h("span", {}, s)))),
      [() => this._stepGuest(), () => this._stepItems(), () => this._stepCheck()][d.step]());
  }
  _step(n) { this.draft.step = n; this.error = ""; this._render(); this.shadowRoot.querySelector("main").scrollTop = 0; }
  _buttons(back, next) { return h("div", { class: "bar end" }, back, next); }

  _stepGuest() {
    const d = this.draft, g = d.guest, stay = this.stay, mode = this.cur.settings.number_mode, ask = mode !== "auto";
    const contacts = this._sorted();
    const use = (c) => { ADDRESS.forEach((k) => { g[k] = c[k] || ""; }); d.contact_id = c.id; this._render(); };
    const text = (key, props = {}) => h("input", { value: g[key], autocomplete: "off", oninput: (e) => { g[key] = e.target.value; }, ...props });
    const nights = h("div", { class: "hint" });
    // Höhere Nummer als vorgeschlagen: danach wird von dort weitergezählt
    const numHint = h("div", { class: "muted small full" });
    const numberHint = () => {
      const n = whole(d.number);
      numHint.textContent = mode === "suggest" && n > this.cur.next_number ? `Danach geht es mit ${n + 1} weiter.` : "";
    };
    numberHint();
    const dep = h("input", { type: "date", value: d.departure, onchange: (e) => { d.departure = e.target.value; update(); } });
    const update = () => {
      const n = nightsOf(d.arrival, d.departure);
      // Nur bei Änderung setzen: Chrome verwirft sonst die halb eingetippte Abreise
      const min = d.arrival ? addDays(d.arrival, 1) : "";
      if (dep.min !== min) dep.min = min;
      nights.textContent = n > 0 ? nightsWord(n) : "";
    };
    const arr = h("input", { type: "date", value: d.arrival, onchange: (e) => {
      d.arrival = e.target.value;
      if (d.arrival && d.departure && nightsOf(d.arrival, d.departure) < 1) { d.departure = addDays(d.arrival, 1); dep.value = d.departure; }
      update();
    } });
    update();
    const next = () => {
      if (ask) {
        const n = whole(d.number);
        if (!n) return this._showError("Bitte die Rechnungsnummer eingeben (nur Ziffern).");
        if (this.cur.invoices.some((i) => i.number === n)) return this._showError(`Die Rechnungsnummer ${n} gibt es schon.`);
      }
      if (!g.name.trim()) return this._showError("Bitte den Namen eingeben.");
      if (!validEmail(g.email.trim())) return this._showError("Bitte eine gültige E-Mail-Adresse eingeben oder das Feld leer lassen.");
      if (stay && nightsOf(d.arrival, d.departure) < 1) return this._showError("Bitte An- und Abreise eingeben. Die Abreise muss nach der Anreise liegen.");
      if (stay && !(whole(d.persons) >= 1 && whole(d.persons) <= 99)) return this._showError("Bitte die Anzahl der Personen eingeben.");
      if (!d.date) return this._showError("Bitte das Rechnungsdatum eingeben.");
      if (!stay && !d.service_date) return this._showError("Bitte das Leistungsdatum eingeben.");
      this._step(1);
    };
    return h("form", { class: "card", noValidate: true, onsubmit: (e) => { e.preventDefault(); next(); } },
      ask && [h("h2", {}, "Rechnungsnummer"), h("div", { class: "grid" },
        field(mode === "suggest" ? "Nummer (vorgeschlagen, änderbar)" : "Nummer, z. B. aus der Registrierkasse", h("input", { inputMode: "numeric", autocomplete: "off", value: d.number, oninput: (e) => { d.number = e.target.value; numberHint(); } }), "wide"),
        numHint)],
      h("h2", {}, stay ? "Gast" : "Empfänger"),
      h("div", { class: "grid" },
        field("Anrede", select(SALUTATIONS.map((s) => [s, s || "Keine"]), g.salutation, (v) => { g.salutation = v; })),
        field(contacts.length ? "Name – tippen, um im Adressbuch zu suchen" : "Name", this._nameSearch(contacts, use), "wide"),
        field("Straße", text("street"), "full"),
        field("PLZ und Ort", text("city")), field("Land", text("country"), "wide"),
        field("E-Mail (optional, für den Versand)", text("email", { type: "email", inputMode: "email" }), "full")),
      h("h2", {}, stay ? "Aufenthalt" : "Datum"),
      h("div", { class: "grid" },
        !stay && field("Leistungsdatum", h("input", { type: "date", value: d.service_date, onchange: (e) => { d.service_date = e.target.value; } })),
        stay && field("Anreise", arr), stay && field("Abreise", dep),
        stay && field("Personen", h("input", { type: "number", min: 1, max: 99, inputMode: "numeric", value: d.persons, oninput: (e) => { d.persons = e.target.value; } })),
        field("Rechnungsdatum", h("input", { type: "date", value: d.date, onchange: (e) => { d.date = e.target.value; } })),
        nights),
      this._buttons(h("button", { type: "button", onclick: () => this._go("list") }, "Abbrechen"), h("button", { class: "primary", type: "submit" }, "Weiter")));
  }

  /** Namensfeld mit Vorschlägen aus dem Adressbuch: alle Wörter müssen in Name, Straße oder Ort vorkommen */
  _nameSearch(contacts, use) {
    const g = this.draft.guest;
    const list = h("div", { class: "suggestions", role: "listbox", hidden: true });
    let hits = [], active = -1;
    const show = () => {
      const words = g.name.toLowerCase().split(/\s+/).filter(Boolean);
      hits = words.length ? contacts.filter((c) => { const t = [c.name, c.street, c.city].join(" ").toLowerCase(); return words.every((w) => t.includes(w)); }).slice(0, 8) : [];
      // Steht genau dieser Eintrag schon im Feld, braucht es keinen Vorschlag
      if (hits.length === 1 && hits[0].id === this.draft.contact_id && sameName(hits[0].name, g.name)) hits = [];
      active = -1;
      list.replaceChildren(...hits.map((c, i) => h("div", { role: "option", class: "option", onmousedown: (e) => { e.preventDefault(); use(c); } },
        h("div", {}, c.name), h("div", { class: "muted small" }, [c.street, c.city, c.country].filter(Boolean).join(", ") || "ohne Adresse"))));
      list.hidden = !hits.length;
    };
    const mark = () => [...list.children].forEach((o, i) => o.classList.toggle("active", i === active));
    const input = h("input", { value: g.name, autocomplete: "off", role: "combobox", "aria-autocomplete": "list",
      oninput: (e) => { g.name = e.target.value; if (this.draft.contact_id && !contacts.some((c) => c.id === this.draft.contact_id && sameName(c.name, g.name))) this.draft.contact_id = null; show(); },
      onfocus: () => contacts.length && show(),
      onblur: () => setTimeout(() => { list.hidden = true; }, 150),
      onkeydown: (e) => {
        if (list.hidden || !hits.length) return;
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); active = (active + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length; mark(); }
        else if (e.key === "Enter" && active >= 0) { e.preventDefault(); use(hits[active]); }
        else if (e.key === "Escape") list.hidden = true;
      } });
    return h("div", { class: "combo" }, input, list);
  }

  _stepItems() {
    const d = this.draft, stay = this.stay, { positions, vat_rates: vats } = this.cur.settings, nights = stay ? nightsOf(d.arrival, d.departure) : 0;
    // Personenzahl kommt aus dem Aufenthalt, solange sie hier nicht geändert wurde
    const countOf = (it) => it.count ?? (stay ? d.persons : "");
    const sumBox = h("div", { class: "total" });
    const updates = [];
    // Faktor für Anzahl, Personen und Nächte; null, solange die Anzahl fehlt
    const factor = (p, it) => {
      if (it.total) return 1;
      const count = counted(p) ? whole(countOf(it)) : 1;
      return count == null ? null : count * (perNight(p) ? nights : 1);
    };
    const lineSum = (p, it) => {
      const price = cents(it.price), n = factor(p, it);
      return price == null || n == null ? null : amounts(price * n, it.vat, it.basis).gross;
    };
    const customGross = (c) => { const v = cents(c.price); return v == null ? null : amounts(v, c.vat, c.basis).gross; };
    const update = () => { updates.forEach((f) => f()); sumBox.textContent = `Gesamt ${eur(positions.reduce((s, p, i) => s + (d.items[i].on ? lineSum(p, d.items[i]) || 0 : 0), 0) + d.custom.reduce((s, c) => s + (customGross(c) || 0), 0))}`; };
    // MwSt-Satz, Netto, MwSt, Brutto: das zuletzt getippte Betragsfeld gilt, der Rest rechnet live mit
    const money4 = (it) => {
      const make = (basis) => h("input", { class: basis, inputMode: "decimal", placeholder: "0,00", autocomplete: "off", oninput: (e) => { it.price = e.target.value; it.basis = basis; update(); } });
      const box = { net: make("net"), gross: make("gross") }, tax = h("output", {});
      const show = (typing) => {
        const v = cents(it.price), both = v == null ? null : amounts(v, it.vat, it.basis);
        for (const k of ["net", "gross"]) {
          if (k === it.basis) { if (!typing) box[k].value = it.price; } else box[k].value = both ? plain(both[k]) : "";
        }
        tax.textContent = both ? money(both.gross - both.net) : "–";
      };
      show(false);
      updates.push(() => show(true));
      return h("div", { class: "amounts" },
        field("MwSt-Satz", select(vats.map((v) => [v, `${v} %`]), it.vat, (v) => { it.vat = Number(v); update(); })),
        field("Netto €", box.net), h("div", { class: "field" }, h("span", {}, "MwSt €"), tax), field("Brutto €", box.gross));
    };
    const freeRow = () => ({ name: "", price: "", basis: "net", vat: vats.find((v) => v > 0) ?? vats[0] });
    // Ohne Vorlagen gleich mit einer leeren freien Position beginnen
    if (!d.custom.length && !positions.some((p) => !p.last)) d.custom.push(freeRow());

    const rows = positions.map((p, i) => {
      const it = d.items[i];
      const extras = [];
      if (counted(p)) extras.push(field(perPerson(p) ? "Personen" : "Anzahl", h("input", { type: "number", min: 1, inputMode: "numeric", value: countOf(it), oninput: (e) => { it.count = e.target.value; update(); } }), "narrow"));
      if (p.variable && p.unit !== "pauschal") extras.push(field("Betrag gilt", select([["unit", UNITS[p.unit]], ["total", stay ? "für den ganzen Aufenthalt" : "gesamt"]], it.total ? "total" : "unit", (v) => { it.total = v === "total"; update(); })));
      const info = h("span", { class: "muted small block" });
      const four = money4(it);
      const extra = h("div", { class: "extra" }, extras);
      const row = h("div", { class: "pos" },
        h("div", { class: "head" },
          h("label", { class: "check" },
            h("input", { type: "checkbox", checked: it.on, onchange: (e) => {
              it.on = e.target.checked; update();
              if (it.on && !it.price) four.querySelector(`.${it.basis}`).focus();
            } }),
            h("span", { class: "grow" }, p.name, info)), four),
        extras.length > 0 && extra);
      updates.push(() => {
        row.classList.toggle("on", it.on);
        extra.hidden = four.hidden = !it.on;
        const n = factor(p, it), s = lineSum(p, it);
        const unit = p.unit === "pauschal" ? "pauschal" : UNITS[p.unit];
        // Zeilensumme nur, wenn sie nicht ohnehin im Bruttofeld steht
        info.textContent = it.on ? (it.total || p.unit === "pauschal" ? "" : n > 1 && s != null ? `${unit} · ${n} × = ${eur(s)}` : unit)
          : p.variable ? "Betrag variabel" : `${eur(p.price)} ${unit}`;
      });
      return row;
    });
    const custom = d.custom.map((c, i) => h("div", { class: "pos on free" }, h("div", { class: "head" },
      field("Bezeichnung", h("input", { value: c.name, maxLength: 80, autocomplete: "off", oninput: (e) => { c.name = e.target.value; } }), "grow"),
      money4(c),
      h("button", { class: "icon", type: "button", title: "Position entfernen", onclick: () => { d.custom.splice(i, 1); this._render(); } }, icon("delete-outline")))));
    const addCustom = h("button", { type: "button", class: "add", onclick: () => {
      d.custom.push(freeRow());
      this._render();
      [...this.shadowRoot.querySelectorAll(".free .grow input")].at(-1).focus();
    } }, icon("plus"), "Freie Position hinzufügen");
    update();

    const next = async (button) => {
      const items = [];
      for (const [i, p] of positions.entries()) {
        const it = d.items[i];
        if (!it.on) continue;
        const out = { id: p.id };
        if (counted(p)) {
          out.count = whole(countOf(it));
          if (!out.count) return this._showError(`${p.name}: Bitte die Anzahl${perPerson(p) ? " der Personen" : ""} eingeben.`);
        }
        Object.assign(out, { price: cents(it.price), basis: it.basis, vat: it.vat, total: it.total });
        if (!out.price) return this._showError(`${p.name}: Bitte einen gültigen Betrag eingeben.`);
        items.push(out);
      }
      for (const c of d.custom) {
        if (!c.name.trim() && !c.price.trim()) continue; // leere Zeile
        const price = cents(c.price);
        if (!c.name.trim()) return this._showError("Freie Position: Bitte eine Bezeichnung eingeben.");
        if (!price) return this._showError(`${c.name}: Bitte einen gültigen Betrag eingeben.`);
        items.push({ custom: true, name: c.name, price, basis: c.basis, vat: c.vat });
      }
      if (!items.length) return this._showError("Bitte mindestens eine Position anhaken oder hinzufügen.");
      d.payload = { guest: d.guest, date: d.date, items, contact_id: d.contact_id, ...(this.cur.settings.number_mode !== "auto" ? { number: whole(d.number) } : {}), ...(stay ? { arrival: d.arrival, departure: d.departure, persons: whole(d.persons) } : { service_date: d.service_date }) };
      await this._run(button, async () => { d.preview = await this._ws("calc", { company: this.cid, draft: d.payload }); this._step(2); });
    };
    const button = h("button", { class: "primary", type: "submit" }, "Weiter");
    return h("form", { class: "card", onsubmit: (e) => { e.preventDefault(); next(button); } },
      h("h2", {}, "Was kommt auf die Rechnung?"),
      stay && h("p", { class: "muted" }, `${nightsWord(nights)}, ${personsWord(whole(d.persons))}`),
      // Positionen »immer am Schluss« (z. B. Trinkgeld) stehen nach den freien Positionen
      rows.filter((_, i) => !positions[i].last), custom, addCustom, rows.filter((_, i) => positions[i].last),
      sumBox, this._buttons(h("button", { type: "button", onclick: () => this._step(0) }, "Zurück"), button));
  }

  _summary(inv) {
    const g = inv.guest;
    return h("div", {},
      h("p", {}, h("b", {}, [g.salutation, g.name].filter(Boolean).join(" ")), [g.street, g.city, g.country].filter(Boolean).map((t) => [h("br"), t])),
      h("p", { class: "muted" }, `${inv.arrival ? `${day(inv.arrival)} – ${day(inv.departure)} · ${nightsWord(inv.nights)} · ${personsWord(inv.persons)}` : `Leistungsdatum ${day(inv.service_date)}`} · Rechnungsdatum ${day(inv.date)}`),
      h("table", {},
        inv.lines.map((l) => h("tr", {}, h("td", {}, l.name, l.detail && h("span", { class: "muted small block" }, l.detail)), h("td", { class: "muted small" }, `${l.vat} % MwSt.`), h("td", { class: "r" }, eur(l.gross)))),
        h("tr", { class: "line muted small" }, h("td", { colSpan: 2 }, "Netto"), h("td", { class: "r" }, eur(inv.net))),
        Object.entries(inv.taxes).map(([r, v]) => h("tr", { class: "muted small" }, h("td", { colSpan: 2 }, `${r} % MwSt.`), h("td", { class: "r" }, eur(v)))),
        h("tr", { class: "gross" }, h("td", { colSpan: 2 }, "Gesamt"), h("td", { class: "r" }, eur(inv.gross)))));
  }

  /** Detailseite einer Rechnung: alles, was im PDF steht, ohne es öffnen zu müssen */
  _invoiceView(inv) {
    const back = () => { this.openInvoice = null; this._render(); };
    const deletable = this._deletable(inv);
    const canShare = !!navigator.canShare?.({ files: [new File([""], "a.pdf", { type: "application/pdf" })] });
    const run = (fn) => (e) => this._run(e.currentTarget, fn);
    const contact = this.cur.contacts.find((c) => c.id === inv.contact_id);
    const s = inv.sender, g = inv.guest;
    const rows = (pairs) => pairs.filter(([, v]) => v).map(([k, v]) => h("div", { class: "kv" }, h("span", { class: "muted" }, k), h("span", {}, v)));
    return h("div", {},
      h("div", { class: "bar" },
        h("button", { onclick: back }, icon("arrow-left"), this.tab === "contacts" ? "Zurück" : "Rechnungen"),
        h("span", { class: "grow" }),
        h("button", { class: "primary", onclick: run(() => this._open(inv, false)) }, icon("file-pdf-box"), "PDF öffnen"),
        h("button", { class: "icon", title: "Per E-Mail senden", onclick: run(() => this._mail(inv)) }, icon("email-outline")),
        canShare && h("button", { class: "icon", title: "PDF teilen", onclick: run(() => this._share(inv)) }, icon("share-variant")),
        this._menu(inv, deletable, back)),
      h("section", { class: "card" },
        h("div", { class: "head-line" }, h("h2", {}, `Rechnung ${inv.number}`), h("span", { class: "big-sum" }, eur(inv.gross))),
        h("div", { class: "grid two facts" },
          h("div", {}, h("div", { class: "muted small" }, inv.arrival ? "Aufenthalt" : "Leistungsdatum"),
            inv.arrival ? `${day(inv.arrival)} – ${day(inv.departure)}, ${nightsWord(inv.nights)}, ${personsWord(inv.persons)}` : day(inv.service_date)),
          h("div", {}, h("div", { class: "muted small" }, "Rechnungsdatum"), day(inv.date))),
        h("table", { class: "lines" },
          h("tr", { class: "muted small" }, h("th", {}, "Position"), h("th", { class: "r" }, "Netto"), h("th", { class: "r" }, "MwSt."), h("th", { class: "r" }, "Brutto")),
          inv.lines.map((l) => h("tr", {},
            h("td", {}, l.name, l.detail && h("span", { class: "muted small block" }, l.detail)),
            h("td", { class: "r" }, money(l.net)),
            h("td", { class: "r" }, money(l.tax), h("span", { class: "muted small block" }, `${l.vat} %`)),
            h("td", { class: "r" }, h("b", {}, money(l.gross))))),
          h("tr", { class: "line" }, h("td", {}, "Summe"), h("td", { class: "r" }, money(inv.net)), h("td", { class: "r" }, money(inv.gross - inv.net)), h("td", { class: "r" }, h("b", {}, eur(inv.gross))))),
        Object.keys(inv.taxes).length > 1 && h("p", { class: "muted small taxes" }, Object.entries(inv.taxes).map(([r, v]) => `${r} % MwSt.: ${eur(v)}`).join(" · "))),
      h("div", { class: "grid two cols" },
        h("section", { class: "card" },
          h("h2", {}, "Empfänger"),
          h("p", {}, h("b", {}, [g.salutation, g.name].filter(Boolean).join(" ")), [g.street, g.city, g.country].filter(Boolean).map((t) => [h("br"), t])),
          this._emailOf(inv) && h("p", { class: "muted" }, this._emailOf(inv)),
          contact && this.tab !== "contacts" && h("button", { class: "flat", onclick: () => { this._go("contacts"); this.openContact = contact.id; this._render(); } }, icon("card-account-details-outline"), "Im Adressbuch")),
        h("section", { class: "card" },
          h("h2", {}, "Absender"),
          rows([["Name", s.owner || s.company], ["Adresse", [s.street, s.city, s.country].filter(Boolean).join(", ")], ["UID", s.uid],
                ["Bank", s.bank], ["IBAN", s.iban], ["BIC", s.bic]]),
          s.note && h("p", { class: "muted small" }, s.note))),
      h("p", { class: "muted small center-text" }, `Datei: ${fileName(inv)}`));
  }

  _sorted() { return [...this.cur.contacts].sort(byName); }

  /** Hinweis, was mit der Adresse passiert: sie kommt beim Erstellen immer ins Adressbuch */
  _addressNote() {
    const d = this.draft, g = d.preview.guest;
    const same = this.cur.contacts.filter((c) => sameName(c.name, g.name));
    const old = same.find((c) => c.id === d.contact_id) || same[0];
    if (old && ADDRESS.every((k) => (old[k] || "") === g[k] || (k === "email" && !g[k]))) return null;
    return h("p", { class: "muted small note" }, icon("card-account-details-outline"),
      old ? "Die geänderte Adresse wird im Adressbuch aktualisiert." : "Die Adresse wird ins Adressbuch übernommen.");
  }

  _stepCheck() {
    const d = this.draft;
    return h("section", { class: "card" },
      h("h2", {}, `Rechnung ${d.preview.number}`),
      this._summary(d.preview),
      this._addressNote(),
      this._buttons(h("button", { onclick: () => this._step(1) }, "Zurück"),
        h("button", { class: "primary", onclick: (e) => this._run(e.currentTarget, async () => {
          const res = await this._ws("create", { company: this.cid, draft: d.payload });
          this._setData(res.state);
          this.created = res.invoice;
          this.warning = res.warning;
          this.draft = null;
          this._go("done");
        }) }, icon("file-check-outline"), "Rechnung erstellen")));
  }

  _done() {
    const inv = this.created;
    const canShare = !!navigator.canShare?.({ files: [new File([""], "a.pdf", { type: "application/pdf" })] });
    const run = (fn) => (e) => this._run(e.currentTarget, fn);
    return h("section", { class: "card done" },
      icon("check-circle-outline"),
      h("h2", {}, `Rechnung ${inv.number} ist erstellt`),
      h("p", { class: "muted" }, `${inv.guest.name} · ${eur(inv.gross)}`),
      this.warning && h("p", { class: "warning", role: "alert" }, this.warning),
      this._emailOf(inv) && h("div", { class: "bar center" },
        h("button", { class: "primary", onclick: run(() => this._mail(inv)) }, icon("email-outline"), `E-Mail an ${this._emailOf(inv)}`)),
      h("div", { class: "bar center" },
        !this._emailOf(inv) && h("button", { onclick: run(() => this._mail(inv)) }, icon("email-outline"), "E-Mail senden"),
        canShare && h("button", { class: this._emailOf(inv) ? "" : "primary", onclick: run(() => this._share(inv)) }, icon("share-variant"), "PDF teilen"),
        h("button", { class: canShare || this._emailOf(inv) ? "" : "primary", onclick: run(() => this._open(inv, true)) }, icon("download"), "PDF herunterladen"),
        h("button", { onclick: run(() => this._open(inv, false)) }, icon("file-pdf-box"), "PDF öffnen")),
      h("button", { class: "flat", onclick: () => this._go("list") }, "Zur Übersicht"));
  }

  // ------------------------------------------------------------ Adressbuch
  /** Rechnungen eines Kunden: über die Verknüpfung, bei älteren über den Namen */
  _invoicesOf(c) {
    const ids = new Set(this.cur.contacts.map((x) => x.id));
    return this.cur.invoices.filter((i) => (ids.has(i.contact_id) ? i.contact_id === c.id : sameName(i.guest.name, c.name)));
  }

  _contacts() {
    if (this.contact) return this._contactForm();
    const inv = this.cur.invoices.find((i) => i.id === this.openInvoice);
    if (inv) return this._invoiceView(inv);
    const open = this.cur.contacts.find((c) => c.id === this.openContact);
    if (open) return this._contactView(open);
    const own = new Map(this.cur.contacts.map((c) => [c.id, this._invoicesOf(c)]));
    const last = (c) => own.get(c.id).reduce((m, i) => (i.date > m ? i.date : m), "");
    const sum = (c) => own.get(c.id).reduce((s, i) => s + i.gross, 0);
    return h("div", {},
      h("div", { class: "bar" },
        h("button", { class: "primary big", onclick: () => { this.contact = Object.fromEntries(ADDRESS.map((k) => [k, ""])); this._render(); } }, icon("plus"), "Neue Adresse"),
        this._missingRecipients() > 0 && h("button", { onclick: (e) => this._run(e.currentTarget, async () => {
          const res = await this._ws("contacts_from_invoices", { company: this.cid });
          this._setData(res.state);
          this._render();
          this._toast(`${res.added} ${res.added === 1 ? "Empfänger" : "Empfänger"} ins Adressbuch übernommen.`);
        }) }, icon("account-multiple-plus-outline"), `${this._missingRecipients()} Empfänger aus Rechnungen übernehmen`)),
      this._finder("contacts", {
        items: this.cur.contacts,
        text: (c) => ADDRESS.map((k) => c[k]).join(" "),
        sorts: {
          name: ["Name A–Z", byName],
          name_desc: ["Name Z–A", (a, b) => byName(b, a)],
          city: ["PLZ und Ort", (a, b) => a.city.localeCompare(b.city, "de", { numeric: true }) || byName(a, b)],
          last: ["Letzte Rechnung zuerst", (a, b) => last(b).localeCompare(last(a)) || byName(a, b)],
          sum: ["Höchster Umsatz zuerst", (a, b) => sum(b) - sum(a) || byName(a, b)],
        },
        row: (c) => {
          const n = own.get(c.id).length;
          return h("button", { class: "row link", onclick: () => { this.openContact = c.id; this._render(); } },
            h("div", { class: "grow" }, [c.salutation, c.name].filter(Boolean).join(" "), h("div", { class: "muted small" }, [c.street, c.city, c.country, c.email].filter(Boolean).join(", "))),
            h("div", { class: "muted small right" }, n ? [`${n} ${n === 1 ? "Rechnung" : "Rechnungen"}`, h("br"), eur(sum(c))] : "Keine Rechnungen"),
            icon("chevron-right"));
        },
        empty: `Das Adressbuch ${this.name} ist leer. Adressen kommen beim Erstellen einer Rechnung automatisch hierher, du kannst sie aber auch selbst anlegen.`,
      }));
  }

  _missingRecipients() {
    const known = new Set(this.cur.contacts.map((c) => c.name.toLowerCase()));
    return new Set(this.cur.invoices.map((i) => i.guest.name.toLowerCase()).filter((n) => !known.has(n))).size;
  }

  _contactView(c) {
    const invoices = this._invoicesOf(c).sort((a, b) => b.date.localeCompare(a.date) || b.number - a.number);
    return h("div", {},
      h("div", { class: "bar" },
        h("button", { onclick: () => { this.openContact = null; this._render(); } }, icon("arrow-left"), "Adressbuch"),
        h("span", { class: "grow" }),
        h("button", { onclick: () => { this.contact = { ...c }; this._render(); } }, icon("pencil-outline"), "Bearbeiten"),
        h("button", { onclick: (e) => {
          if (!confirm(`${c.name} aus dem Adressbuch ${this.name} löschen? Rechnungen bleiben unverändert.`)) return;
          this._run(e.currentTarget, async () => { this._setData(await this._ws("delete_contact", { company: this.cid, contact_id: c.id })); this._render(); });
        } }, icon("delete-outline"), "Löschen")),
      h("section", { class: "card" },
        h("h2", {}, [c.salutation, c.name].filter(Boolean).join(" ")),
        [c.street, c.city, c.country].filter(Boolean).map((t) => h("div", {}, t)),
        c.email && h("div", {}, h("a", { href: `mailto:${c.email}` }, c.email))),
      h("h2", {}, `${invoices.length} ${invoices.length === 1 ? "Rechnung" : "Rechnungen"}`, invoices.length > 0 && ` · ${eur(invoices.reduce((s, i) => s + i.gross, 0))}`),
      invoices.length > 0 && h("section", { class: "card rows" }, invoices.map((i) => this._invoiceRow(i, false))));
  }

  _contactForm() {
    const c = this.contact;
    const text = (key, props = {}) => h("input", { value: c[key] || "", maxLength: 120, autocomplete: "off", oninput: (e) => { c[key] = e.target.value; }, ...props });
    const button = h("button", { class: "primary", type: "submit" }, "Speichern");
    return h("form", { class: "card", noValidate: true, onsubmit: (e) => { e.preventDefault(); this._run(button, async () => {
      if (!validEmail((c.email || "").trim())) throw new Error("Bitte eine gültige E-Mail-Adresse eingeben oder das Feld leer lassen.");
      this._setData(await this._ws("save_contact", { company: this.cid, contact: c }));
      this.contact = null;
      this._render();
    }); } },
      h("h2", {}, c.id ? "Adresse bearbeiten" : "Neue Adresse"),
      h("div", { class: "grid" },
        field("Anrede", select(SALUTATIONS.map((s) => [s, s || "Keine"]), c.salutation, (v) => { c.salutation = v; })),
        field("Name", text("name"), "wide"), field("Straße", text("street"), "full"),
        field("PLZ und Ort", text("city")), field("Land", text("country"), "wide"),
        field("E-Mail", text("email", { type: "email", inputMode: "email" }), "full")),
      this._buttons(h("button", { type: "button", onclick: () => { this.contact = null; this._showError(""); this._render(); } }, "Abbrechen"), button));
  }

  // ------------------------------------------------------------ Firmen
  _newCompany() {
    const f = (this.newForm ??= { name: "", stay: false });
    const first = !this.cid;
    const button = h("button", { class: "primary", type: "submit" }, "Firma anlegen");
    return h("form", { class: "card", onsubmit: (e) => { e.preventDefault(); this._run(button, async () => {
      if (!f.name.trim()) throw new Error("Bitte einen Namen eingeben.");
      const res = await this._ws("add_company", { name: f.name, stay: f.stay });
      this.newForm = null;
      this._setData(res.state);
      this._go("settings", res.id);
    }); } },
      h("h2", {}, first ? "Willkommen! Lege zuerst eine Firma an." : "Neue Firma"),
      h("p", { class: "muted small" }, "Jede Firma hat eigene Rechnungsnummern, Positionen, Absenderdaten, ein eigenes Logo und Adressbuch. Den Namen siehst du nur hier im Panel, auf der Rechnung stehen die Absenderdaten."),
      h("div", { class: "grid" }, field("Name, z. B. Restaurant", h("input", { value: f.name, maxLength: 40, autocomplete: "off", oninput: (e) => { f.name = e.target.value; } }), "wide")),
      h("label", { class: "inline" }, h("input", { type: "checkbox", checked: f.stay, onchange: (e) => { f.stay = e.target.checked; } }), "Beherbergung: An- und Abreise abfragen"),
      first ? h("p", { class: "muted small" }, "Hast du eine Export-Datei? Dann kannst du sie stattdessen importieren.") : null,
      this._buttons(first ? this._importButton() : h("button", { type: "button", onclick: () => { this.newForm = null; this._go("list"); } }, "Abbrechen"), button));
  }

  // ------------------------------------------------------------ Einstellungen
  _importButton() {
    const file = h("input", { type: "file", accept: ".json,application/json", hidden: true, onchange: (e) => {
      const f = e.target.files[0];
      e.target.value = "";
      if (f) this._run(button, () => this._import(f));
    } });
    const button = h("button", { type: "button", onclick: () => file.click() }, icon("upload"), "Importieren", file);
    return button;
  }

  _transfer() {
    return h("section", { class: "card" },
      h("h2", {}, "Komplett-Export und Import"),
      h("p", { class: "muted small" }, "Alle Firmen mit Einstellungen, Logos, Adressbüchern und Rechnungsdaten als JSON-Datei, zum Sichern oder Umziehen. Die PDFs selbst sind nicht enthalten, sie werden aus den Daten neu erzeugt. Die Datei enthält Kundenadressen und Bankdaten, also sicher aufbewahren."),
      h("p", { class: "muted small" }, "Beim Import werden die Einstellungen ersetzt, Adressen und Rechnungen ergänzt. Vorhandene Rechnungen bleiben unverändert."),
      h("div", { class: "bar" },
        h("button", { onclick: (e) => this._run(e.currentTarget, async () => {
          if (this.dirty) throw new Error("Bitte zuerst speichern, sonst fehlen deine Änderungen im Export.");
          await this._download("export");
        }) }, icon("download"), "Exportieren"), this._importButton()));
  }

  async _import(file) {
    let data;
    try { data = JSON.parse(await file.text()); } catch { throw new Error("Die Datei ist kein gültiges JSON."); }
    const list = Object.values(data?.companies || {});
    const names = list.map((c) => c?.settings?.name).filter(Boolean).join(", ");
    const count = list.reduce((s, c) => s + (c?.invoices?.length || 0), 0);
    if (names && !confirm(`Importieren: ${names} mit ${count} Rechnungen?\n\nEinstellungen gleichnamiger Firmen werden ersetzt, Adressen und Rechnungen ergänzt.`)) return;
    this._setData(await this._ws("import", { data }));
    this.form = null;
    this.dirty = false;
    this.savedNote = "Importiert";
    this._go(this.cid ? "settings" : "list");
  }

  async _logoCard() {
    const box = h("div", { class: "logo" });
    const show = async () => {
      if (!this.cur.has_logo) return box.replaceChildren(h("span", { class: "muted small" }, "Kein Logo. Die Rechnung kommt auch ohne aus."));
      const { data } = await this._ws("logo", { company: this.cid });
      box.replaceChildren(data ? h("img", { src: `data:image/*;base64,${data}`, alt: "Logo" }) : "");
    };
    const file = h("input", { type: "file", accept: "image/png,image/jpeg", hidden: true, onchange: (e) => {
      const f = e.target.files[0];
      e.target.value = "";
      if (!f) return;
      this._run(upload, async () => {
        if (f.size > 1e6) throw new Error("Das Logo darf höchstens 1 MB groß sein.");
        const data = await new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = fail; r.readAsDataURL(f); });
        this._setData(await this._ws("set_logo", { company: this.cid, data }));
        await show();
        remove.hidden = false;
      });
    } });
    const upload = h("button", { onclick: () => file.click() }, icon("image-plus"), "Logo hochladen", file);
    const remove = h("button", { hidden: !this.cur.has_logo, onclick: (e) => {
      if (!confirm("Logo entfernen? Bereits erstellte PDFs bleiben unverändert.")) return;
      this._run(e.currentTarget, async () => { this._setData(await this._ws("set_logo", { company: this.cid, data: null })); await show(); remove.hidden = true; });
    } }, icon("delete-outline"), "Entfernen");
    show().catch((e) => this._showError(e.message || String(e)));
    return [box, h("div", { class: "bar" }, upload, remove),
      h("p", { class: "muted small" }, "PNG oder JPEG, höchstens 1 MB. Es steht rechts oben auf der Rechnung, höchstens 63 × 25 mm.")];
  }

  _mailCard(f, dirty) {
    const m = f.mail;
    const sample = this.cur.invoices.at(-1);
    const preview = h("pre", { class: "mail-preview" });
    const show = () => {
      preview.hidden = !sample;
      if (sample) preview.textContent = `Betreff: ${mailText(m.subject || "Rechnung {nummer}", sample)}\n\n${mailText(m.body, sample)}`;
    };
    show();
    const edit = (key) => (e) => { m[key] = e.target.value; dirty(); show(); };
    return h("section", { class: "card" },
      h("h2", {}, "E-Mail"),
      h("div", { class: "grid" }, field("Versand", select([["eml", "Entwurf mit PDF im Anhang (.eml), z. B. für Outlook unter Windows"], ["mailto", "E-Mail-Link (mailto), PDF separat anhängen"]], m.method, (v) => { m.method = v; dirty(); this._render(); }), "full")),
      h("p", { class: "muted small" }, m.method === "eml"
        ? "»Per E-Mail senden« lädt einen fertigen Entwurf mit Empfänger, Betreff, Text und dem PDF im Anhang herunter. Öffnest du die Datei, geht in Outlook eine neue Mail auf, die du nur noch absendest. Dafür muss Outlook unter Windows das Standardprogramm für .eml-Dateien sein."
        : "»Per E-Mail senden« öffnet eine neue E-Mail in deinem Mailprogramm mit Empfänger, Betreff und Text. Ein mailto-Link kann keine Dateien anhängen. Deshalb wird das PDF auf Wunsch gleichzeitig heruntergeladen, und du ziehst es in die Mail."),
      h("div", { class: "grid" },
        field("Betreff", h("input", { value: m.subject, maxLength: 200, placeholder: "Rechnung {nummer}", oninput: edit("subject") }), "full")),
      field("Text", h("textarea", { rows: 10, maxLength: 2000, value: m.body, oninput: edit("body") })),
      h("p", { class: "muted small" }, "Platzhalter: ", MAIL_FIELDS.map(([k, label], i) => [i ? ", " : "", h("code", {}, `{${k}}`), ` ${label}`])),
      m.method === "mailto" && h("label", { class: "inline" }, h("input", { type: "checkbox", checked: m.download, onchange: (e) => { m.download = e.target.checked; dirty(); } }), "PDF dabei herunterladen"),
      sample && h("p", { class: "muted small" }, `Vorschau mit Rechnung ${sample.number}:`),
      preview);
  }

  _shareCard(f, dirty) {
    const status = h("p", { class: "muted small", role: "status" });
    const sample = h("p", { class: "small path-sample" });
    const inv = this.cur.invoices.at(-1) || { date: today(), number: this.cur.next_number, guest: { name: "Name" } };
    const example = () => { sample.textContent = `Beispiel: ${f.export.share.trim() || "Freigabe"}/${exportPath(inv, f.export.folder)}`; };
    example();
    const check = h("button", { onclick: () => this._run(check, async () => {
      status.textContent = "";
      const { path } = await this._ws("check_share", { share: f.export.share.trim() });
      status.textContent = `Verbunden: ${path}`;
    }) }, icon("lan-connect"), "Verbindung prüfen");
    const missing = h("button", { onclick: () => this._run(missing, async () => {
      if (this.dirty) throw new Error("Bitte zuerst speichern.");
      status.textContent = "";
      const { copied } = await this._ws("export_missing", { company: this.cid });
      status.textContent = copied ? `${copied} ${copied === 1 ? "Rechnung" : "Rechnungen"} auf die Freigabe kopiert.` : "Auf der Freigabe fehlt nichts.";
    }) }, icon("folder-sync-outline"), "Fehlende exportieren");
    return h("section", { class: "card" },
      h("h2", {}, "Export auf Netzwerkfreigabe"),
      h("p", { class: "muted small" }, "Jede neue Rechnung wird zusätzlich als PDF auf eine Freigabe kopiert, z. B. ein NAS. Die Freigabe richtest du in Home Assistant unter Einstellungen > System > Speicher > Netzwerkspeicher ein. Hier trägst du ihren Namen ein. Leer lassen, um nichts zu exportieren."),
      h("div", { class: "grid" },
        field("Name der Freigabe", h("input", { value: f.export.share, maxLength: 64, autocomplete: "off", placeholder: "z. B. Rechnungen", oninput: (e) => { f.export.share = e.target.value; dirty(); example(); } }), "wide"),
        field("Ordner auf der Freigabe", h("input", { value: f.export.folder, maxLength: 200, autocomplete: "off", placeholder: "leer: direkt in die Freigabe", oninput: (e) => { f.export.folder = e.target.value; dirty(); example(); } }), "full")),
      h("p", { class: "muted small" }, "Unterordner mit / trennen. Platzhalter: ", [["jahr", "2026"], ["monat", "01 bis 12"], ["quartal", "Q1 bis Q4"]].map(([k, v], i) => [i ? ", " : "", h("code", {}, `{${k}}`), ` ${v}`]), ". Fehlende Ordner werden angelegt, der Dateiname ist fest. Bereits exportierte Dateien bleiben nach einer Änderung im alten Ordner liegen."),
      sample,
      h("div", { class: "bar" }, check, f.export.share && this.cur.invoices.length > 0 && missing),
      status,
      h("p", { class: "muted small" }, "Vorhandene Dateien auf der Freigabe werden nie überschrieben oder gelöscht."));
  }

  _settings() {
    if (!this.form) {
      const s = structuredClone(this.cur.settings);
      // Ältere Integration im Hintergrund: fehlende Felder mit Standardwerten
      s.export = { share: "", folder: "{jahr}", ...s.export };
      s.mail = { subject: "", body: "", method: "mailto", download: true, ...s.mail };
      this.form = { ...s, start_number: String(s.start_number), vat_text: s.vat_rates.join(", "), positions: s.positions.map((p) => ({ ...p, price: plain(p.price) })) };
    }
    const f = this.form, dirty = () => { this.dirty = true; saved.textContent = ""; };
    const saved = h("span", { class: "muted", role: "status" }, this.savedNote || "");
    this.savedNote = "";
    const redraw = () => { dirty(); this._render(); };
    const rates = () => String(f.vat_text).split(/[\s,;]+/).filter(Boolean).map(whole);
    const vats = () => { const r = rates().filter((v) => v != null && v < 100); return r.length ? [...new Set(r)].sort((a, b) => a - b) : this.cur.settings.vat_rates; };

    const position = (p, i) => {
      const price = h("input", { inputMode: "decimal", value: p.variable ? "" : p.price, disabled: p.variable, placeholder: p.variable ? "im Assistenten" : "0,00", oninput: (e) => { p.price = e.target.value; dirty(); } });
      const check = (key, label, after) => h("label", { class: "inline" }, h("input", { type: "checkbox", checked: p[key], onchange: (e) => { p[key] = e.target.checked; dirty(); after?.(); } }), label);
      const move = (n) => { const [x] = f.positions.splice(i, 1); f.positions.splice(i + n, 0, x); redraw(); };
      const choices = vats().includes(p.vat) ? vats() : [...vats(), p.vat].sort((a, b) => a - b);
      return h("div", { class: "edit" },
        h("div", { class: "grid" },
          field("Bezeichnung", h("input", { value: p.name, maxLength: 80, oninput: (e) => { p.name = e.target.value; dirty(); } }), "wide"),
          field("Preis in € (brutto)", price),
          field("Berechnung", select(Object.entries(UNITS).filter(([u]) => f.stay || u === p.unit || !perNight({ unit: u })), p.unit, (v) => { p.unit = v; dirty(); }), "wide"),
          field("MwSt.", select(choices.map((v) => [v, `${v} %`]), p.vat, (v) => { p.vat = Number(v); dirty(); }))),
        h("div", { class: "opts" },
          check("variable", "Betrag im Assistenten abfragen", () => this._render()),
          check("preselected", "Vorausgewählt"),
          check("last", "Immer am Schluss"),
          h("span", { class: "grow" }),
          h("button", { class: "icon", title: "Nach oben", disabled: i === 0, onclick: () => move(-1) }, icon("arrow-up")),
          h("button", { class: "icon", title: "Nach unten", disabled: i === f.positions.length - 1, onclick: () => move(1) }, icon("arrow-down")),
          h("button", { class: "icon", title: "Position entfernen", onclick: () => { f.positions.splice(i, 1); redraw(); } }, icon("delete-outline"))));
    };

    const save = async () => {
      const start = whole(f.start_number);
      if (!start) throw new Error("Startnummer: ganze Zahl ab 1 erwartet");
      const vat_rates = rates();
      if (!vat_rates.length || vat_rates.some((v) => v == null || v > 99)) throw new Error("Steuersätze: ganze Zahlen von 0 bis 99, mit Komma getrennt");
      const positions = f.positions.map((p) => {
        const price = p.variable ? null : cents(p.price);
        if (!p.variable && price == null) throw new Error(`${p.name || "Position"}: Bitte einen gültigen Preis eingeben`);
        return { ...p, price };
      });
      const { vat_text, ...settings } = f;
      this._setData(await this._ws("save_settings", { company: this.cid, settings: { ...settings, export: { share: f.export.share.trim(), folder: f.export.folder }, start_number: start, vat_rates, positions } }));
      this.form = null;
      this.dirty = false;
      this.savedNote = "Gespeichert";
      this._render();
    };

    const remove = () => {
      if (!confirm(`Firma ${this.name} mit Einstellungen, Logo und Adressbuch löschen?`)) return;
      this._run(removeButton, async () => { this._setData(await this._ws("delete_company", { company: this.cid })); this.dirty = false; this._go("list", this.cid); });
    };
    const removeButton = h("button", { class: "danger", onclick: remove }, icon("delete-outline"), "Firma löschen");
    const logo = h("div", {});
    this._logoCard().then((parts) => logo.replaceChildren(...parts));

    return h("div", {},
      h("section", { class: "card" },
        h("h2", {}, "Firma"),
        h("div", { class: "grid" },
          field("Name im Panel", h("input", { value: f.name, maxLength: 40, oninput: (e) => { f.name = e.target.value; dirty(); } }), "wide"),
          field("Steuersätze in %", h("input", { value: f.vat_text, autocomplete: "off", placeholder: "0, 10, 20", oninput: (e) => { f.vat_text = e.target.value; dirty(); }, onchange: () => this._render() }))),
        h("label", { class: "inline" }, h("input", { type: "checkbox", checked: f.stay, onchange: (e) => { f.stay = e.target.checked; redraw(); } }), "Beherbergung: An- und Abreise abfragen"),
        h("p", { class: "muted small" }, f.stay ? "Der Assistent fragt nach An- und Abreise und Personen, Positionen können pro Nacht rechnen." : "Der Assistent fragt nach dem Leistungsdatum.")),
      h("section", { class: "card" }, h("h2", {}, "Logo"), logo),
      h("section", { class: "card" },
        h("h2", {}, "Rechnungsnummer"),
        h("div", { class: "grid" }, field("Vergabe", select([["auto", "Automatisch fortlaufend"], ["suggest", "Vorgeschlagen, im Assistenten änderbar"], ["manual", "Immer von Hand, z. B. aus der Registrierkasse"]], f.number_mode, (v) => { f.number_mode = v; redraw(); }), "full")),
        f.number_mode === "manual" ? h("p", { class: "muted small" }, "Der Assistent fragt bei jeder Rechnung nach der Nummer und lehnt bereits verwendete ab.") : [h("div", { class: "grid" }, field("Startnummer", h("input", { inputMode: "numeric", value: f.start_number, oninput: (e) => { f.start_number = e.target.value; dirty(); } }))),
        h("p", { class: "muted small" }, `Die nächste Rechnung bekommt die Nummer ${this.cur.next_number}. Danach zählt sie automatisch weiter. Bereits vergebene Nummern werden nie doppelt verwendet. Jede Firma hat ihren eigenen Nummernkreis.${f.number_mode === "suggest" ? " Gibst du im Assistenten eine höhere Nummer ein, geht es danach von dort weiter." : ""}`)]),
      h("section", { class: "card" },
        h("h2", {}, "Positionen"),
        f.positions.map(position),
        h("button", { onclick: () => { f.positions.push({ id: "", name: "", unit: "pauschal", variable: false, price: "", vat: vats().find((v) => v > 0) ?? vats()[0], preselected: false, last: false }); redraw(); } }, icon("plus"), "Position hinzufügen")),
      h("section", { class: "card" },
        h("h2", {}, "Angaben auf der Rechnung"),
        h("div", { class: "grid two" }, SENDER.map(([k, label]) => field(label, h("input", { value: f.sender[k], maxLength: 120, oninput: (e) => { f.sender[k] = e.target.value; dirty(); } })))),
        field("Hinweistext (optional, steht über der Summe)", h("textarea", { rows: 3, maxLength: 600, value: f.sender.note, oninput: (e) => { f.sender.note = e.target.value; dirty(); } })),
        h("p", { class: "muted small" }, "Änderungen gelten nur für neue Rechnungen.")),
      this._mailCard(f, dirty),
      this._shareCard(f, dirty),
      this._transfer(),
      this.cur.invoices.length === 0 && h("section", { class: "card" },
        h("h2", {}, "Firma löschen"),
        h("p", { class: "muted small" }, "Geht nur, solange es keine Rechnungen gibt. Rechnungen müssen aufbewahrt werden."),
        removeButton),
      h("div", { class: "bar end sticky" }, saved, h("button", { class: "primary", onclick: (e) => this._run(e.currentTarget, save) }, "Speichern")));
  }
}

const STYLE = `
:host { display: flex; flex-direction: column; height: 100%; background: var(--primary-background-color, #fafafa); color: var(--primary-text-color, #212121); font-family: var(--ha-font-family-body, Roboto, system-ui, sans-serif); font-size: 15px; line-height: 1.45; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
header { display: flex; align-items: center; gap: 8px; min-height: var(--header-height, 56px); padding: env(safe-area-inset-top) 12px 0; background: var(--app-header-background-color, var(--primary-color, #03a9f4)); color: var(--app-header-text-color, #fff); flex: none; }
header button { background: none; border: 0; color: inherit; }
.menu { display: none; } :host([narrow]) .menu { display: inline-flex; }
nav { display: flex; align-self: stretch; }
nav button { border-radius: 0; padding: 0 16px; font-size: 16px; min-height: 48px; border-bottom: 3px solid transparent; opacity: .8; }
nav button.active { border-color: currentColor; opacity: 1; }
main { flex: 1; overflow-y: auto; padding: 20px 16px calc(24px + env(safe-area-inset-bottom)); }
.areas { display: flex; gap: 4px; padding: 4px; margin-bottom: 16px; border-radius: 12px; background: color-mix(in srgb, var(--primary-text-color, #212121) 8%, transparent); }
.areas button { flex: 1; border: 0; } .areas .active { background: var(--ha-card-background, var(--card-background-color, #fff)); box-shadow: 0 1px 3px rgba(0, 0, 0, .25); }
.areaname { font-size: 20px; font-weight: 500; margin-bottom: 14px; }
main > * { max-width: 760px; margin-inline: auto; }
h2 { font-size: 18px; font-weight: 500; margin: 0 0 12px; }
form h2:not(:first-child) { margin-top: 24px; }
p { margin: 0 0 12px; }
.muted { color: var(--secondary-text-color, #727272); } .small { font-size: 13px; } .block { display: block; }
.card { background: var(--ha-card-background, var(--card-background-color, #fff)); border: 1px solid var(--divider-color, #e0e0e0); border-radius: var(--ha-card-border-radius, 12px); padding: 20px; margin-bottom: 16px; }
.empty { text-align: center; color: var(--secondary-text-color, #727272); padding: 40px 20px; }
.error { background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); border-left: 4px solid var(--error-color, #db4437); border-radius: 6px; padding: 12px 14px; margin-bottom: 16px; }
button { font: inherit; font-weight: 500; display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 42px; padding: 0 16px; border-radius: 10px; border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color, #212121); cursor: pointer; }
button:disabled { opacity: .4; cursor: default; }
button.primary { background: var(--primary-color, #03a9f4); border-color: transparent; color: var(--text-primary-color, #fff); }
button.big { min-height: 48px; padding: 0 20px; } button.flat { border: 0; color: var(--primary-color, #03a9f4); }
button.icon { border: 0; padding: 0; width: 42px; flex: none; }
button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px; }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 16px; } .end { justify-content: flex-end; margin: 20px 0 0; } .center { justify-content: center; margin: 20px 0 12px; }
.wizard .end { justify-content: space-between; }
.sticky { position: sticky; bottom: calc(-24px - env(safe-area-inset-bottom)); background: var(--primary-background-color, #fafafa); padding: 12px 0 calc(24px + env(safe-area-inset-bottom)); margin: 0; }
.grid + p { margin-top: 10px; }
.rows { padding: 4px 0; }
.row { display: flex; align-items: center; gap: 14px; padding: 10px 12px 10px 20px; } .row + .row { border-top: 1px solid var(--divider-color, #e0e0e0); }
.nr { font-weight: 600; min-width: 40px; } .grow { flex: 1; min-width: 0; overflow-wrap: anywhere; } .sum { font-variant-numeric: tabular-nums; white-space: nowrap; font-weight: 500; }
.actions { display: flex; }
.steps { display: flex; gap: 8px; list-style: none; padding: 0; margin: 0 0 16px; }
.steps li { flex: 1; display: flex; align-items: center; gap: 8px; color: var(--secondary-text-color, #727272); font-size: 14px; }
.steps b { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; background: var(--divider-color, #ddd); color: var(--primary-text-color, #212121); flex: none; font-size: 13px; }
.steps .now { color: var(--primary-text-color, #212121); font-weight: 500; } .steps .now b, .steps .past b { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
.grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; } .grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: 14px; }
.wide { grid-column: span 2; } .full, .hint { grid-column: 1 / -1; } .hint { font-weight: 500; } .hint:empty { display: none; }
.field { display: flex; flex-direction: column; gap: 4px; min-width: 0; } .field > span { font-size: 13px; color: var(--secondary-text-color, #727272); }
input:not([type=checkbox]), select, textarea { font: inherit; font-size: 16px; width: 100%; min-height: 44px; padding: 8px 12px; border: 1px solid var(--input-outlined-idle-border-color, var(--divider-color, #bbb)); border-radius: 8px; background: var(--primary-background-color, #fff); color: inherit; color-scheme: light dark; }
.path-sample { word-break: break-all; }
.mail-preview { white-space: pre-wrap; font: inherit; font-size: 14px; margin: 8px 0 0; padding: 12px; border-radius: 8px; background: color-mix(in srgb, var(--primary-text-color, #212121) 6%, transparent); }
code { font-size: 13px; }
input:disabled { opacity: .6; }
input[type=checkbox] { width: 22px; height: 22px; accent-color: var(--primary-color, #03a9f4); flex: none; margin: 0; }
.pos { border: 1px solid var(--divider-color, #ddd); border-radius: 10px; margin-bottom: 10px; } .pos.on { border-color: var(--primary-color, #03a9f4); }
.check { display: flex; align-items: center; gap: 14px; padding: 12px 16px; cursor: pointer; font-weight: 500; } .check .muted { font-weight: 400; }
.extra { display: flex; flex-wrap: wrap; gap: 12px; padding: 0 16px 14px 52px; } .extra .field { flex: 1 1 190px; } .extra .narrow { flex: 0 1 130px; }
.head { display: flex; align-items: center; gap: 12px; padding: 12px 16px; } .head .check { flex: 1 1 150px; min-width: 0; padding: 0; min-height: 44px; }
.free .head { align-items: flex-end; } .free .head > button { margin-left: -6px; }
.amounts { display: grid; grid-template-columns: 84px 100px 76px 100px; gap: 8px; } .amounts input, .amounts select { padding-inline: 10px; } .amounts input, .amounts output { text-align: right; font-variant-numeric: tabular-nums; }
.amounts output { min-height: 44px; display: flex; align-items: center; justify-content: flex-end; }
.finder { display: flex; gap: 12px; margin-bottom: 12px; } .finder input { flex: 1; min-width: 0; } .finder input, .finder select { background: var(--ha-card-background, var(--card-background-color, #fff)); } .finder > div { flex: 0 1 240px; min-width: 0; }
.row.link { width: 100%; border: 0; border-radius: 0; text-align: left; font-weight: 400; justify-content: flex-start; } .row.link + .row.link { border-top: 1px solid var(--divider-color, #e0e0e0); } .right { text-align: right; }
.add { width: 100%; margin-bottom: 10px; border-style: dashed; } .pick { margin-bottom: 14px; }
.row .main { flex: 1; min-width: 0; display: flex; align-items: center; gap: 14px; border: 0; padding: 0; border-radius: 6px; text-align: left; font-weight: 400; justify-content: flex-start; min-height: 44px; }
.row .main:hover .grow > div:first-child { text-decoration: underline; }
.head-line { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; } .big-sum { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }
.facts { margin: 6px 0 16px; } .lines th { font-weight: 500; text-align: left; padding: 0 8px 6px 0; } .lines th.r { text-align: right; padding-right: 0; }
.lines td.r { padding-left: 10px; } .lines tr + tr td { border-top: 1px solid var(--divider-color, #eee); } .taxes { margin: 10px 0 0; text-align: right; }
.cols { gap: 16px; margin-bottom: 0; } .cols .card { margin-bottom: 16px; } .kv { display: flex; justify-content: space-between; gap: 12px; padding: 3px 0; } .kv span:last-child { text-align: right; overflow-wrap: anywhere; }
.center-text { text-align: center; }
.menu-wrap { position: relative; } .menu-list { position: absolute; right: 0; top: 100%; z-index: 5; min-width: 220px; padding: 6px 0; background: var(--ha-card-background, var(--card-background-color, #fff)); border: 1px solid var(--divider-color, #ddd); border-radius: 10px; box-shadow: 0 4px 16px rgba(0, 0, 0, .2); }
.menu-list button { width: 100%; justify-content: flex-start; border: 0; border-radius: 0; font-weight: 400; padding: 0 16px; } .menu-list button:hover { background: color-mix(in srgb, var(--primary-text-color, #212121) 8%, transparent); }
.menu-list .danger { color: var(--error-color, #db4437); }
.toast { position: fixed; left: 50%; bottom: calc(24px + env(safe-area-inset-bottom)); transform: translateX(-50%); z-index: 10; max-width: 90vw; padding: 12px 18px; border-radius: 10px; background: var(--primary-text-color, #212121); color: var(--primary-background-color, #fff); box-shadow: 0 4px 16px rgba(0, 0, 0, .3); }
.combo { position: relative; } .suggestions { position: absolute; left: 0; right: 0; top: 100%; z-index: 5; margin-top: 4px; max-height: 320px; overflow-y: auto; background: var(--ha-card-background, var(--card-background-color, #fff)); border: 1px solid var(--divider-color, #ddd); border-radius: 10px; box-shadow: 0 4px 16px rgba(0, 0, 0, .2); }
.option { padding: 8px 12px; cursor: pointer; } .option + .option { border-top: 1px solid var(--divider-color, #eee); } .option:hover, .option.active { background: color-mix(in srgb, var(--primary-color, #03a9f4) 14%, transparent); }
.note { display: flex; align-items: center; gap: 10px; margin-top: 18px; }
.warning { background: color-mix(in srgb, var(--warning-color, #ffa600) 16%, transparent); border-left: 4px solid var(--warning-color, #ffa600); border-radius: 6px; padding: 12px 14px; text-align: left; }
.areas .add-company { flex: none; width: 44px; padding: 0; }
.logo { min-height: 60px; margin-bottom: 12px; display: flex; align-items: center; } .logo img { max-width: 240px; max-height: 96px; object-fit: contain; }
button.danger { color: var(--error-color, #db4437); border-color: currentColor; }
.total { text-align: right; font-size: 20px; font-weight: 600; margin-top: 16px; }
table { width: 100%; border-collapse: collapse; } td { padding: 6px 8px 6px 0; vertical-align: top; } .r { text-align: right; padding-right: 0; white-space: nowrap; font-variant-numeric: tabular-nums; }
.line td { border-top: 1px solid var(--divider-color, #ddd); padding-top: 10px; } .gross td { font-size: 20px; font-weight: 600; }
.done { text-align: center; padding: 36px 20px; } .done > ha-icon { --mdc-icon-size: 56px; color: var(--success-color, #43a047); margin-bottom: 8px; }
.edit { border-bottom: 1px solid var(--divider-color, #ddd); padding-bottom: 12px; margin-bottom: 16px; }
.opts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 18px; margin-top: 10px; } .inline { display: inline-flex; align-items: center; gap: 8px; min-height: 42px; cursor: pointer; }
@media (max-width: 560px) {
  header { padding-inline: 4px; gap: 0; } nav { flex: 1; min-width: 0; } nav button { flex: 1; padding: 0 4px; font-size: 14px; }
  .grid, .grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); } .card { padding: 16px; } .rows { padding: 4px 0; }
  .steps li:not(.now) span { display: none; } .steps li:not(.now) { flex: none; }
  .row { flex-wrap: wrap; padding: 10px 16px; } .actions { width: 100%; justify-content: flex-end; min-width: 0; }
  .extra { padding-left: 16px; } .head { flex-wrap: wrap; } .head .check { flex-basis: 100%; } .amounts { flex: 1 1 100%; grid-template-columns: 1fr 1fr; }
  .grid.cols { grid-template-columns: 1fr; } .row .main { flex: 1 1 100%; }
  .free .head > .grow { flex: 1 1 60%; } .finder > div { flex: 1 1 0; } .free .amounts { order: 3; } .row.link { flex-wrap: nowrap; }
}
`;

if (!customElements.get("invoice-generator-panel")) customElements.define("invoice-generator-panel", InvoiceGeneratorPanel);
