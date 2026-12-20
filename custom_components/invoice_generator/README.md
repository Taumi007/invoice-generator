# Invoice Generator

Panel »Rechnungen« (nur für Administratoren): Assistent für fortlaufend nummerierte Rechnungen als PDF.

- `model.py`: Rechenlogik, Prüfung, Export/Import, Dateinamen; ohne Home Assistant
- `files.py`: PDFs, Logos, Export auf eine Netzwerkfreigabe; ohne Home Assistant
- `pdf.py`: PDF mit `fpdf2==2.9.0`, Schrift Carlito (SIL OFL, `assets/Carlito-LICENSE.txt`)
- `legacy.py`: einmalige Übernahme aus der Vorgängerversion `apartment_rechnungen`
- `__init__.py`: Speicherung, Websocket-Befehle (`invoice_generator/…`), Downloads für PDF, ZIP und JSON
- `frontend/panel.js`: Panel als Web Component ohne Build-Schritt
- `tests/test_invoice.py`: Tests ohne Home Assistant, `python tests/test_invoice.py [ausgabe.pdf]`

Beträge sind ganze Cent. Die Rundung in `model.py` (`_amounts`, `split_gross`) und in `panel.js` (`amounts`) muss gleich bleiben.
