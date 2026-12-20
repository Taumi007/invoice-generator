# Invoice Generator für Home Assistant

Erstellt Rechnungen als PDF direkt in Home Assistant, mit eigenem Panel »Rechnungen« in der Seitenleiste (nur für Administratoren). Die Oberfläche ist auf Deutsch.

## Funktionen

- **Mehrere Firmen**, z. B. Restaurant und Ferienwohnung, jede mit eigenem Nummernkreis, eigenen Positionen, Absenderdaten, Logo und Adressbuch
- **Assistent in drei Schritten**: Empfänger, Positionen, Kontrolle
- **Beherbergung**: auf Wunsch mit An- und Abreise, Personen und Preisen pro Nacht oder pro Person und Nacht
- **Positionen** pauschal, pro Stück, pro Person oder pro Nacht; Betrag fest oder im Assistenten abgefragt; Netto und Brutto rechnen live in beide Richtungen, der eingetippte Betrag bleibt auf den Cent genau
- **Steuersätze je Firma einstellbar**, z. B. 0, 10, 13, 20 (Österreich) oder 0, 7, 19 (Deutschland)
- **Rechnungsnummer** automatisch fortlaufend, vorgeschlagen und änderbar (eine höhere Nummer setzt den Zähler weiter) oder immer von Hand, z. B. aus einer Registrierkasse
- **Adressbuch**: jede Rechnungsadresse wird automatisch übernommen; beim Tippen des Namens schlägt der Assistent passende Einträge vor; Kundenansicht mit allen Rechnungen
- **Detailseite** je Rechnung mit allen Positionen, Steuern, Empfänger und Absender; Herunterladen, Archivieren auf der Freigabe und Löschen im Dreipunkt-Menü
- **Per E-Mail senden**: fertiger E-Mail-Entwurf mit PDF im Anhang (.eml, z. B. für Outlook unter Windows) oder ein mailto-Link; Empfänger, Betreff und Text aus einer Vorlage je Firma
- **Export auf eine Netzwerkfreigabe** (z. B. NAS): jede neue Rechnung als `yyyymmdd_Rechnung_<Nummer>_<Kunde>.pdf` in einem einstellbaren Ordner, z. B. `{jahr}` oder `Buchhaltung/{jahr}/{quartal}`
- **Alle Rechnungen einer Firma als ZIP**
- **Komplett-Export und Import** als JSON: alle Firmen mit Einstellungen, Logos, Adressbüchern und Rechnungsdaten, zum Sichern oder Umziehen

## Installation

### Über den Marketplace (HACS)

1. Einstellungen > Marketplace > ⋮ > Benutzerdefinierte Repositories
2. `https://github.com/Taumi007/invoice-generator` als Typ »Integration« hinzufügen
3. »Invoice Generator« herunterladen und Home Assistant neu starten
4. Einstellungen > Geräte & Dienste > Integration hinzufügen > »Invoice Generator«

### Von Hand

Den Ordner `custom_components/invoice_generator` nach `/config/custom_components/` kopieren, Home Assistant neu starten und die Integration hinzufügen.

## Einrichtung

Beim ersten Öffnen des Panels legst du eine Firma an. In den Einstellungen der Firma trägst du Absenderdaten, Bankverbindung, Positionen, Steuersätze und das Logo ein.

### Export auf ein NAS

1. In Home Assistant unter Einstellungen > System > Speicher > Netzwerkspeicher hinzufügen eine Freigabe einrichten, Verwendung »Freigabe« (`/share/<Name>`) oder »Medien« (`/media/<Name>`).
2. Im Panel in den Einstellungen der Firma den Namen dieser Freigabe eintragen und »Verbindung prüfen«.
3. Optional den Ordner auf der Freigabe anpassen, Unterordner mit `/` getrennt. Platzhalter: `{jahr}`, `{monat}` (01–12), `{quartal}` (Q1–Q4). Standard ist `{jahr}`, leer heißt direkt in die Freigabe. Der Dateiname ist fest.

Ab dann wird jede neue Rechnung zusätzlich auf die Freigabe kopiert. Ist sie nicht erreichbar, wird die Rechnung trotzdem erstellt und das Panel zeigt einen Hinweis; mit »Fehlende exportieren« holst du das nach. Dateien auf der Freigabe werden nie überschrieben oder gelöscht.

### E-Mail

Im Adressbuch und im Assistenten gibt es ein Feld für die E-Mail-Adresse. In den Einstellungen der Firma legst du Betreff und Text der E-Mail fest. Platzhalter: `{nummer}`, `{datum}`, `{betrag}`, `{name}`, `{zeitraum}` (Aufenthalt bzw. Leistungsdatum), `{absender}`. »Per E-Mail senden« gibt es am Ende des Assistenten, auf der Detailseite und im Dreipunkt-Menü. Unter »Versand« wählst du, wie die E-Mail entsteht:

- **Entwurf mit PDF im Anhang (.eml)**: Das Panel lädt eine E-Mail-Datei mit Empfänger, Betreff, Text und dem PDF herunter. Outlook unter Windows öffnet sie dank `X-Unsent: 1` als neue Mail, die du nur noch absendest. Dafür muss Outlook das Standardprogramm für .eml-Dateien sein.
- **E-Mail-Link (mailto)**: öffnet das Standard-Mailprogramm auf jedem Gerät. Anhänge kann ein solcher Link nicht mitgeben; deshalb wird das PDF auf Wunsch gleichzeitig heruntergeladen.

## Daten

| Was | Wo |
|---|---|
| Einstellungen, Adressbücher, Rechnungsdaten | `/config/.storage/invoice_generator` |
| PDFs | `/config/invoice_generator/<Firma>/<Jahr>/` |
| Logos | `/config/invoice_generator/logos/` |

Alles liegt im Konfigurationsordner und ist damit in den Home-Assistant-Backups enthalten. Beim Entfernen der Integration bleiben die Daten erhalten, weil Rechnungen aufbewahrt werden müssen.

Rechnungen sind nur löschbar, solange sie die jüngste der Firma sind (bei automatischen Nummern), damit keine Lücken entstehen.

## Entwicklung

    python3 -m venv .venv
    .venv/bin/pip install fpdf2==2.9.0
    .venv/bin/python -B custom_components/invoice_generator/tests/test_invoice.py
    .venv/bin/python -B tools/testserver.py

Der Testserver zeigt das Panel ohne Home Assistant auf http://localhost:8799.

## Lizenz

MIT. Die Schrift Carlito steht unter der SIL Open Font License, siehe `custom_components/invoice_generator/assets/Carlito-LICENSE.txt`.
