"""Invoice Generator: fortlaufend nummerierte Rechnungen als PDF, mit eigenem Panel."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import hashlib
from http import HTTPStatus
import io
import json
import logging
from pathlib import Path
from typing import Any
import uuid
from urllib.parse import quote
import zipfile

from aiohttp import web
import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.http import KEY_HASS
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from . import legacy, model
from .const import (DATA_DIR, DOMAIN, EXPORT_URL, PANEL_ELEMENT, PANEL_TITLE, PANEL_URL, PDF_URL, STATIC_URL,
                    STORAGE_KEY, STORAGE_VERSION, ZIP_URL)
from .files import ExportError, Files

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
FRONTEND_DIR = Path(__file__).parent / "frontend"
COMPANY = {vol.Required("company"): str}


class Book:
    """Einstellungen und Rechnungen aller Firmen. Jede Firma hat einen eigenen Nummernkreis."""

    def __init__(self, hass: HomeAssistant, store: Store, data: dict[str, Any]) -> None:
        self.hass = hass
        self.store = store
        self.data = model.upgrade(data)
        self.lock = asyncio.Lock()
        self.files = Files(Path(hass.config.path(DATA_DIR)))
        self.logos: set[str] = set()

    async def _job(self, func: Callable[..., Any], *args: Any) -> Any:
        return await self.hass.async_add_executor_job(func, *args)

    async def refresh_logos(self) -> None:
        def scan() -> set[str]:
            return {cid for cid in self.data["companies"] if self.files.logo_path(cid)}

        self.logos = await self._job(scan)

    def state(self) -> dict[str, Any]:
        return {"companies": {cid: {**c, "next_number": model.next_number(c), "has_logo": cid in self.logos}
                              for cid, c in self.data["companies"].items()}}

    def company(self, company_id: str) -> dict[str, Any]:
        try:
            return self.data["companies"][company_id]
        except KeyError:
            raise model.InvoiceError("Diese Firma gibt es nicht mehr. Bitte die Seite neu laden.") from None

    def calc(self, company_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        company = self.company(company_id)
        return model.build_invoice(company_id, company["settings"], draft, model.pick_number(company, draft))

    def find(self, invoice_id: str) -> dict[str, Any] | None:
        return next((i for c in self.data["companies"].values() for i in c["invoices"] if i["id"] == invoice_id), None)

    async def _commit(self, company_id: str, **changes: Any) -> None:
        companies = self.data["companies"]
        await self._replace({**self.data, "companies": {**companies, company_id: {**companies[company_id], **changes}}})

    async def _replace(self, data: dict[str, Any]) -> None:
        # Erst speichern, dann übernehmen: schlägt das Schreiben fehl, bleibt der alte Stand gültig
        await self.store.async_save(data)
        self.data = data

    # ------------------------------------------------------------ Firmen
    async def add_company(self, raw: dict[str, Any]) -> str:
        async with self.lock:
            data, company_id = model.add_company(self.data, raw)
            await self._replace(data)
            return company_id

    async def delete_company(self, company_id: str) -> None:
        async with self.lock:
            self.company(company_id)
            await self._replace(model.delete_company(self.data, company_id))
            await self._job(self.files.set_logo, company_id, None)
            self.logos.discard(company_id)

    async def save_settings(self, company_id: str, raw: dict[str, Any]) -> None:
        async with self.lock:
            self.company(company_id)
            await self._commit(company_id, settings=model.clean_settings(raw))

    async def set_logo(self, company_id: str, data: str | None) -> None:
        async with self.lock:
            self.company(company_id)
            await self._job(self.files.set_logo, company_id, data)
        await self.refresh_logos()

    async def logo(self, company_id: str) -> str | None:
        return await self._job(self.files.logo_b64, company_id)

    # ------------------------------------------------------------ Rechnungen
    async def create(self, company_id: str, draft: dict[str, Any]) -> dict[str, Any]:
        async with self.lock:
            invoice = self.calc(company_id, draft)
            invoice["id"] = uuid.uuid4().hex
            company = self.company(company_id)
            # Die Adresse kommt immer ins Adressbuch; ein Eintrag mit gleichem Namen wird aktualisiert
            contact_id = model.match_contact(company["contacts"], invoice["guest"]["name"], draft.get("contact_id"))
            # Ohne Angabe im Assistenten bleibt eine bekannte E-Mail-Adresse im Adressbuch stehen
            known = next((c for c in company["contacts"] if c["id"] == contact_id), {})
            contacts = model.put_contact(company["contacts"], {**invoice["guest"], "email": invoice["guest"]["email"] or known.get("email", "")}, contact_id)
            invoice["contact_id"] = contact_id or contacts[-1]["id"]
            invoices = [*model.link_invoices(company["invoices"], company["contacts"]), invoice]
            settings = company["settings"]
            # Vorausgefüllte Nummer überschrieben: ab der eingegebenen weiterzählen
            if settings["number_mode"] == "suggest" and invoice["number"] > model.next_number(company):
                settings = {**settings, "start_number": invoice["number"] + 1}
            await self._job(self.files.write_pdf, invoice)
            await self._commit(company_id, contacts=contacts, invoices=invoices, settings=settings)
        warning = None
        share = company["settings"]["export"]["share"]
        if share:
            try:
                await self._job(self.files.export, share, invoice, company["settings"]["export"]["folder"])
            except ExportError as err:
                _LOGGER.warning("Rechnung %s: %s", invoice["number"], err)
                warning = f"Die Rechnung ist gespeichert, aber nicht auf der Freigabe: {err}"
        return {"invoice": invoice, "warning": warning}

    async def delete(self, company_id: str, invoice_id: str) -> None:
        """Bei automatischen Nummern nur die jüngste Rechnung, damit keine Lücken entstehen."""
        async with self.lock:
            company = self.company(company_id)
            invoices = company["invoices"]
            invoice = next((i for i in invoices if i["id"] == invoice_id), None)
            if invoice is None:
                raise model.InvoiceError("Rechnung nicht gefunden")
            if company["settings"]["number_mode"] != "manual" and invoice is not invoices[-1]:
                raise model.InvoiceError("Nur die zuletzt erstellte Rechnung kann gelöscht werden")
            await self._commit(company_id, invoices=[i for i in invoices if i["id"] != invoice_id])
            # Eine schon auf die Freigabe kopierte Datei bleibt dort; sie wird nie gelöscht
            await self._job(self.files.delete_pdf, invoice)

    async def archive(self, company_id: str, invoice_id: str) -> bool:
        """Eine Rechnung auf die Freigabe kopieren; False, wenn sie dort schon liegt."""
        company = self.company(company_id)
        invoice = next((i for i in company["invoices"] if i["id"] == invoice_id), None)
        if invoice is None:
            raise model.InvoiceError("Rechnung nicht gefunden")
        export = company["settings"]["export"]
        return await self._job(self.files.export, export["share"], invoice, export["folder"])

    async def check_share(self, share: str) -> str:
        return await self._job(self.files.check_share, share)

    async def export_missing(self, company_id: str) -> int:
        company = self.company(company_id)
        export = company["settings"]["export"]
        return await self._job(self.files.export_missing, export["share"], list(company["invoices"]), export["folder"])

    # ------------------------------------------------------------ Adressbuch
    async def save_contact(self, company_id: str, raw: dict[str, Any]) -> None:
        async with self.lock:
            company = self.company(company_id)
            contacts = model.put_contact(company["contacts"], raw, raw.get("id"))
            # Erst mit dem alten Adressbuch verknüpfen (Umbenennung), dann neue Einträge zuordnen
            invoices = model.link_invoices(model.link_invoices(company["invoices"], company["contacts"]), contacts)
            await self._commit(company_id, contacts=contacts, invoices=invoices)

    async def contacts_from_invoices(self, company_id: str) -> int:
        async with self.lock:
            company = self.company(company_id)
            contacts = model.contacts_from_invoices(company["contacts"], company["invoices"])
            await self._commit(company_id, contacts=contacts, invoices=model.link_invoices(company["invoices"], contacts))
            return len(contacts) - len(company["contacts"])

    async def delete_contact(self, company_id: str, contact_id: str) -> None:
        async with self.lock:
            contacts = self.company(company_id)["contacts"]
            await self._commit(company_id, contacts=[c for c in contacts if c["id"] != contact_id])

    # ------------------------------------------------------------ Export und Import
    def export_all(self) -> dict[str, Any]:
        return model.export_all(self.data, {cid: self.files.logo_b64(cid) for cid in self.data["companies"]})

    async def import_all(self, raw: dict[str, Any]) -> None:
        async with self.lock:
            data, logos = model.import_all(self.data, raw)
            for company_id, logo in logos.items():
                await self._job(self.files.set_logo, company_id, logo)
            await self._replace(data)
        await self.refresh_logos()

    def build_zip(self, company_id: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for invoice in self.company(company_id)["invoices"]:
                archive.writestr(model.relative_path(invoice), self.files.read_pdf(invoice))
        return buffer.getvalue()


type InvoiceConfigEntry = ConfigEntry[Book]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    for command in (ws_get, ws_add_company, ws_delete_company, ws_save_settings, ws_logo, ws_set_logo, ws_calc,
                    ws_create, ws_delete, ws_save_contact, ws_delete_contact, ws_import, ws_check_share,
                    ws_export_missing, ws_archive, ws_contacts_from_invoices):
        websocket_api.async_register_command(hass, command)
    for view in (PdfView, ZipView, ExportView):
        hass.http.register_view(view)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: InvoiceConfigEntry) -> bool:
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True, atomic_writes=True)
    data = await store.async_load()
    book = Book(hass, store, data or model.empty_store())
    if data is None:
        await _take_over_legacy(hass, book)
    await book.refresh_logos()
    entry.runtime_data = book
    await _register_panel(hass)
    return True


async def _take_over_legacy(hass: HomeAssistant, book: Book) -> None:
    """Beim ersten Start Daten der Vorgängerversion übernehmen; die alten Dateien bleiben unverändert."""
    config_dir = Path(hass.config.config_dir)
    try:
        old = await hass.async_add_executor_job(legacy.load, config_dir)
        if old is None:
            return
        data = legacy.convert(old)
        copied = await hass.async_add_executor_job(legacy.copy_files, config_dir, data, book.files)
    except (OSError, ValueError, KeyError, TypeError) as err:
        _LOGGER.error("Übernahme aus %s fehlgeschlagen, Start mit leeren Daten: %s", legacy.OLD_DOMAIN, err)
        return
    await book._replace(data)
    count = sum(len(c["invoices"]) for c in data["companies"].values())
    _LOGGER.warning("Aus %s übernommen: %s Firmen, %s Rechnungen, %s PDFs. Die alte Integration kann entfernt werden.",
                    legacy.OLD_DOMAIN, len(data["companies"]), count, copied)


async def async_unload_entry(hass: HomeAssistant, entry: InvoiceConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL_URL)
    return True


# Kein async_remove_entry: Rechnungen sind aufbewahrungspflichtig und bleiben
# auch nach dem Entfernen der Integration in .storage und im Datenordner liegen.


async def _register_panel(hass: HomeAssistant) -> None:
    flags = hass.data.setdefault(DOMAIN, {})
    if "base" not in flags:
        file = FRONTEND_DIR / "panel.js"
        digest = await hass.async_add_executor_job(lambda: hashlib.sha1(file.read_bytes()).hexdigest()[:10])
        base = f"{STATIC_URL}/{digest}"
        await hass.http.async_register_static_paths([StaticPathConfig(base, str(FRONTEND_DIR), False)])
        flags["base"] = base
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_ELEMENT,
        frontend_url_path=PANEL_URL,
        module_url=f"{flags['base']}/panel.js",
        sidebar_title=PANEL_TITLE,
        sidebar_icon="mdi:file-document-edit-outline",
        require_admin=True,
        config={},
    )


def _book(hass: HomeAssistant) -> Book | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


async def _answer(hass: HomeAssistant, connection, msg: dict[str, Any], action: Callable[[Book], Awaitable[Any]]) -> None:
    book = _book(hass)
    if book is None:
        connection.send_error(msg["id"], "not_loaded", "Invoice Generator ist nicht geladen")
        return
    try:
        result = await action(book)
    except model.InvoiceError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], result)


def _command(schema: dict[Any, Any]):
    """Websocket-Befehl nur für Administratoren; die Funktion bekommt Book und Nachricht."""

    def wrap(func: Callable[[Book, dict[str, Any]], Awaitable[Any]]):
        @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/{func.__name__.removeprefix('ws_')}", **schema})
        @websocket_api.require_admin
        @websocket_api.async_response
        async def handler(hass: HomeAssistant, connection, msg) -> None:
            await _answer(hass, connection, msg, lambda book: func(book, msg))

        return handler

    return wrap


@_command({})
async def ws_get(book: Book, msg) -> Any:
    return book.state()


@_command({vol.Required("name"): str, vol.Optional("stay", default=False): bool})
async def ws_add_company(book: Book, msg) -> Any:
    company_id = await book.add_company(msg)
    return {"id": company_id, "state": book.state()}


@_command(COMPANY)
async def ws_delete_company(book: Book, msg) -> Any:
    await book.delete_company(msg["company"])
    return book.state()


@_command({**COMPANY, vol.Required("settings"): dict})
async def ws_save_settings(book: Book, msg) -> Any:
    await book.save_settings(msg["company"], msg["settings"])
    return book.state()


@_command(COMPANY)
async def ws_logo(book: Book, msg) -> Any:
    return {"data": await book.logo(msg["company"])}


@_command({**COMPANY, vol.Required("data"): vol.Any(None, str)})
async def ws_set_logo(book: Book, msg) -> Any:
    await book.set_logo(msg["company"], msg["data"])
    return book.state()


@_command({**COMPANY, vol.Required("draft"): dict})
async def ws_calc(book: Book, msg) -> Any:
    return book.calc(msg["company"], msg["draft"])


@_command({**COMPANY, vol.Required("draft"): dict})
async def ws_create(book: Book, msg) -> Any:
    result = await book.create(msg["company"], msg["draft"])
    return {**result, "state": book.state()}


@_command({**COMPANY, vol.Required("invoice_id"): str})
async def ws_delete(book: Book, msg) -> Any:
    await book.delete(msg["company"], msg["invoice_id"])
    return book.state()


@_command({**COMPANY, vol.Required("contact"): dict})
async def ws_save_contact(book: Book, msg) -> Any:
    await book.save_contact(msg["company"], msg["contact"])
    return book.state()


@_command({**COMPANY, vol.Required("contact_id"): str})
async def ws_delete_contact(book: Book, msg) -> Any:
    await book.delete_contact(msg["company"], msg["contact_id"])
    return book.state()


@_command({vol.Required("data"): dict})
async def ws_import(book: Book, msg) -> Any:
    await book.import_all(msg["data"])
    return book.state()


@_command({vol.Required("share"): str})
async def ws_check_share(book: Book, msg) -> Any:
    return {"path": await book.check_share(msg["share"])}


@_command(COMPANY)
async def ws_export_missing(book: Book, msg) -> Any:
    return {"copied": await book.export_missing(msg["company"])}


@_command({**COMPANY, vol.Required("invoice_id"): str})
async def ws_archive(book: Book, msg) -> Any:
    return {"copied": await book.archive(msg["company"], msg["invoice_id"])}


@_command(COMPANY)
async def ws_contacts_from_invoices(book: Book, msg) -> Any:
    added = await book.contacts_from_invoices(msg["company"])
    return {"added": added, "state": book.state()}


def _download(body: bytes, content_type: str, filename: str) -> web.Response:
    return web.Response(body=body, content_type=content_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


class ZipView(HomeAssistantView):
    """Alle Rechnungen einer Firma als ZIP, in Jahresordnern."""

    url = ZIP_URL + "/{company_id}"
    name = "api:invoice_generator:zip"

    async def get(self, request: web.Request, company_id: str) -> web.Response:
        if not request["hass_user"].is_admin:
            raise Unauthorized
        hass = request.app[KEY_HASS]
        book = _book(hass)
        if book is None or company_id not in book.data["companies"]:
            return self.json_message("Firma nicht gefunden", HTTPStatus.NOT_FOUND)
        body = await hass.async_add_executor_job(book.build_zip, company_id)
        name = "".join(ch for ch in book.data["companies"][company_id]["settings"]["name"] if ch.isascii() and ch.isalnum()) or "Firma"
        return _download(body, "application/zip", f"Rechnungen_{name}_{dt_util.now():%Y-%m-%d}.zip")


class ExportView(HomeAssistantView):
    """Komplett-Export: alle Firmen mit Einstellungen, Adressbüchern, Rechnungsdaten und Logos."""

    url = EXPORT_URL
    name = "api:invoice_generator:export"

    async def get(self, request: web.Request) -> web.Response:
        if not request["hass_user"].is_admin:
            raise Unauthorized
        hass = request.app[KEY_HASS]
        book = _book(hass)
        if book is None:
            return self.json_message("Nicht geladen", HTTPStatus.NOT_FOUND)
        data = await hass.async_add_executor_job(book.export_all)
        body = json.dumps(data, ensure_ascii=False, indent=1).encode()
        return _download(body, "application/json", f"Rechnungen_Export_{dt_util.now():%Y-%m-%d}.json")


class PdfView(HomeAssistantView):
    """PDF ausliefern; das Panel ruft die Adresse mit signiertem Link auf."""

    url = PDF_URL + "/{invoice_id}"
    name = "api:invoice_generator:pdf"

    async def get(self, request: web.Request, invoice_id: str) -> web.Response:
        if not request["hass_user"].is_admin:
            raise Unauthorized
        hass = request.app[KEY_HASS]
        book = _book(hass)
        invoice = book.find(invoice_id) if book else None
        if book is None or invoice is None:
            return self.json_message("Rechnung nicht gefunden", HTTPStatus.NOT_FOUND)
        body = await hass.async_add_executor_job(book.files.read_pdf, invoice)
        name = model.file_name(invoice)
        ascii_name = name.encode("ascii", "replace").decode().replace('"', "").replace("?", "_")
        return web.Response(body=body, content_type="application/pdf", headers={
            # filename* (RFC 6266) mit Umlauten, filename als Rückfall für ältere Programme
            "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "private, no-store",
        })
