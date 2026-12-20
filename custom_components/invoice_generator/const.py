"""Konstanten."""

DOMAIN = "invoice_generator"
STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
DATA_DIR = DOMAIN  # Unterordner im HA-Konfigurationsordner: PDFs und Logos
PANEL_URL = "invoice-generator"
PANEL_ELEMENT = "invoice-generator-panel"
PANEL_TITLE = "Rechnungen"
STATIC_URL = "/invoice_generator_static"
PDF_URL = "/api/invoice_generator/pdf"
ZIP_URL = "/api/invoice_generator/zip"
EXPORT_URL = "/api/invoice_generator/export"
