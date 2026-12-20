"""Dateien: PDFs, Logos und Export auf eine Netzwerkfreigabe. Ohne Home Assistant, alles blockierend."""

from __future__ import annotations

import base64
import binascii
import os
from pathlib import Path
from typing import Any

from . import model, pdf

MAX_LOGO = 1_000_000
# Home Assistant bindet Netzwerkfreigaben je nach Verwendung unter /share oder /media ein
SHARE_BASES = (Path("/share"), Path("/media"))


class ExportError(model.InvoiceError):
    """Freigabe nicht erreichbar; die Rechnung selbst ist trotzdem gespeichert."""


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


class Files:
    def __init__(self, root: Path, share_bases: tuple[Path, ...] = SHARE_BASES, require_mount: bool = True) -> None:
        self.root = root
        self.share_bases = share_bases
        self.require_mount = require_mount

    # ------------------------------------------------------------ Logos
    def logo_path(self, company_id: str) -> Path | None:
        for ext in ("png", "jpg"):
            path = self.root / "logos" / f"{company_id}.{ext}"
            if path.is_file():
                return path
        return None

    def logo_b64(self, company_id: str) -> str | None:
        path = self.logo_path(company_id)
        return base64.b64encode(path.read_bytes()).decode() if path else None

    def set_logo(self, company_id: str, data: str | None) -> None:
        """PNG oder JPEG als Base64; None entfernt das Logo."""
        content = None
        if data is not None:
            try:
                content = base64.b64decode(data.split(",")[-1], validate=True)
            except (binascii.Error, ValueError) as err:
                raise model.InvoiceError("Das Logo ist beschädigt") from err
            if len(content) > MAX_LOGO:
                raise model.InvoiceError("Das Logo darf höchstens 1 MB groß sein")
            if content.startswith(b"\x89PNG\r\n\x1a\n"):
                ext = "png"
            elif content.startswith(b"\xff\xd8\xff"):
                ext = "jpg"
            else:
                raise model.InvoiceError("Das Logo muss eine PNG- oder JPEG-Datei sein")
        old = self.logo_path(company_id)
        if content is not None:
            _write(self.root / "logos" / f"{company_id}.{ext}", content)
            if old and old.suffix != f".{ext}":
                old.unlink(missing_ok=True)
        elif old:
            old.unlink(missing_ok=True)

    # ------------------------------------------------------------ PDFs
    def pdf_path(self, invoice: dict[str, Any]) -> Path:
        return self.root / invoice["company_id"] / model.relative_path(invoice)

    def write_pdf(self, invoice: dict[str, Any]) -> bytes:
        content = pdf.render(invoice, self.logo_path(invoice["company_id"]))
        _write(self.pdf_path(invoice), content)
        return content

    def read_pdf(self, invoice: dict[str, Any]) -> bytes:
        """Gespeicherte Datei; fehlt sie, wird sie aus den gespeicherten Daten neu erzeugt."""
        try:
            return self.pdf_path(invoice).read_bytes()
        except FileNotFoundError:
            return self.write_pdf(invoice)

    def delete_pdf(self, invoice: dict[str, Any]) -> None:
        self.pdf_path(invoice).unlink(missing_ok=True)

    # ------------------------------------------------------------ Freigabe
    def share_root(self, share: str) -> Path:
        """Ordner der eingebundenen Freigabe. Nie selbst anlegen: sonst landen Dateien lokal statt auf dem NAS."""
        if not share:
            raise ExportError("Kein Freigabename eingestellt")
        for base in self.share_bases:
            path = base / share
            if path.is_dir() and (not self.require_mount or os.path.ismount(path)):
                return path
        places = " oder ".join(str(b / share) for b in self.share_bases)
        raise ExportError(f"Die Freigabe »{share}« ist nicht eingebunden ({places} fehlt). "
                          "Netzwerkspeicher in Home Assistant unter Einstellungen > System > Speicher prüfen.")

    def check_share(self, share: str) -> str:
        root = self.share_root(share)
        probe = root / ".invoice_generator_test"
        try:
            probe.write_bytes(b"ok")
            probe.unlink()
        except OSError as err:
            raise ExportError(f"In die Freigabe »{share}« kann nicht geschrieben werden: {err.strerror or err}") from err
        return str(root)

    def export(self, share: str, invoice: dict[str, Any], folder: str = model.DEFAULT_FOLDER) -> bool:
        """PDF in <Freigabe>/<Ordner>/ ablegen. Vorhandene Dateien bleiben unverändert; True, wenn kopiert."""
        target = self.share_root(share) / model.export_path(invoice, folder)
        if target.exists():
            return False
        content = self.read_pdf(invoice)
        try:
            _write(target, content)
        except OSError as err:
            raise ExportError(f"Export auf die Freigabe »{share}« fehlgeschlagen: {err.strerror or err}") from err
        return True

    def export_missing(self, share: str, invoices: list[dict[str, Any]], folder: str = model.DEFAULT_FOLDER) -> int:
        self.share_root(share)
        return sum(self.export(share, i, folder) for i in invoices)
