# Energie Impuls Integration für Home Assistant

[![Tests](https://github.com/doenke/ha-energie-impuls/actions/workflows/tests.yaml/badge.svg)](https://github.com/doenke/ha-energie-impuls/actions/workflows/tests.yaml)
[![hassfest](https://github.com/doenke/ha-energie-impuls/actions/workflows/hassfest.yaml/badge.svg)](https://github.com/doenke/ha-energie-impuls/actions/workflows/hassfest.yaml)
![Quality Scale](https://img.shields.io/badge/quality%20scale-platinum-e5e4e2)

Diese benutzerdefinierte Home Assistant-Integration verbindet dein Smart Home mit dem [Energie Impuls](https://energie-impuls.site) von Planville. Sie liest die Energiedaten deiner PV-Anlage und deines Speichers aus und ermöglicht das Steuern der Wallbox direkt über Home Assistant. Außerdem stellt sie intelligente Ladeautomatiken zur Verfügung. Ziel ist es, den zum Laden verwendeten Solarstrom weiter zu optimieren und trotzdem ohne manuellen Eingriff am nächsten Morgen vollgetankt zu haben.

Die Integration erfüllt alle Regeln der [Integration Quality Scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/) bis zur Stufe **Platin** (siehe [`quality_scale.yaml`](custom_components/energie_impuls/quality_scale.yaml)).

## ⚙️ Funktionen

- **Live-Sensoren**: PV-Erzeugung, Netzeinspeisung, Batterie-Ladung, Haushaltsverbrauch, Batterie-Ladezustand
- **Tageswerte**: Solarproduktion heute und gestern, Batterie-Ladung/-Entladung heute (für das Energie-Dashboard geeignet)
- **Wallbox-Steuerung wie in der Energie-Impuls-App**: Sperre, Überschussladen, Hybridladestrom
- **Lademodus** als eine Auswahl statt einzelner Schalter (Sofortladen, Überschuss, Hybrid, nicht laden)
- **Ladeautomatik**, die abhängig von der PV-Leistung umschaltet und dafür sorgt, dass das Auto morgens trotzdem voll ist
- Deutsche und englische Oberfläche, Diagnosedaten, Neu-Anmeldung und Neukonfiguration über die UI

### Unterstützte Geräte

- Energie-Impuls-Systeme von Planville (PV-Anlage mit Speicher), die im Portal [energie-impuls.site](https://energie-impuls.site) sichtbar sind
- Die über das Energie-Impuls-Portal gesteuerten Wallboxen. Mehrere Wallboxen eines Kontos werden unterstützt; jede Wallbox wird als eigenes Gerät angelegt.

Nicht unterstützt sind Geräte, die nicht über das Energie-Impuls-Portal erreichbar sind.

### Beispiel im Dashboard
![Dashboard](images/dashboard.png)

```yaml
- type: tile
  features_position: bottom
  vertical: false
  grid_options:
    columns: full
  entity: select.energie_impuls_wallbox_automatikmodus
  hide_state: true

- type: entities
  entities:
    - entity: select.energie_impuls_wallbox_lademodus
      name: Lademodus
    - entity: sensor.energie_impuls_wallbox_status
      name: Wallbox Status
  footer:
    type: graph
    entity: sensor.energie_impuls_wallbox_ladeleistung
```

---

## 🔧 Installation über den Marketplace (empfohlen)

1. Öffne den Marketplace → **Integrationen**
2. Klicke auf das Menü (⋮) → **Benutzerdefiniertes Repository hinzufügen**
3. Gib `https://github.com/doenke/ha-energie-impuls` ein und wähle **Integration** als Typ.
4. Installiere **Energie Impuls** und starte Home Assistant neu.
5. Gehe zu **Einstellungen → Geräte & Dienste → Integration hinzufügen**
6. Wähle **Energie Impuls** und trage Benutzername und Passwort ein.

## 🧾 Manuelle Installation (alternativ)

1. Lade das [ZIP-Archiv](https://github.com/doenke/ha-energie-impuls/archive/refs/heads/main.zip) herunter.
2. Entpacke es und kopiere den Ordner `custom_components/energie_impuls/` nach `config/custom_components/energie_impuls/`.
3. Starte Home Assistant neu und füge die Integration wie oben beschrieben hinzu.

### Parameter bei der Einrichtung

| Parameter | Beschreibung |
| :-------- | :----------- |
| `Benutzername` | Dein Login (E-Mail-Adresse) bei energie-impuls.site |
| `Passwort` | Das Passwort deines Energie-Impuls-Kontos |

Die Zugangsdaten werden bei der Einrichtung geprüft. Jedes Konto kann nur einmal eingerichtet werden. Nach erfolgreichem Login wird ein Zugriffstoken verwendet und bei Bedarf automatisch erneuert.

Ändert sich dein Passwort, fordert Home Assistant dich automatisch zur erneuten Anmeldung auf. Über **Einstellungen → Geräte & Dienste → Energie Impuls → ⋮ → Neu konfigurieren** kannst du die Zugangsdaten jederzeit selbst ändern.

### ⚙️ Optionen

Über **Einstellungen → Geräte & Dienste → Energie Impuls → Konfigurieren**:

| Option | Standard | Beschreibung |
| :----- | :------: | :----------- |
| `Mindest-PV-Leistung` | 1,5 kW | Schaltschwelle der PV-abhängigen Automatikmodi |
| `Dauer der Über-/Unterschreitung` | 10 min | So lange muss die Schwelle ununterbrochen über- bzw. unterschritten sein, damit umgeschaltet wird |

---

# 🔄 Ladeautomatik

Die Automatik analysiert jede Minute die aktuelle PV-Erzeugung und stellt abhängig vom gewählten Automatikmodus den Lademodus der Wallbox ein.

| Automatikmodus | Beschreibung | Modus über PV-Schwelle | Modus unter PV-Schwelle |
| :------------- | :----------- | :--------------------: | :---------------------: |
| **Hybridautomatik** | Die Wallbox lädt im Hybrid-Modus (mit mind. 6 A), solange die PV-Erzeugung über der Schwelle liegt. Darunter wird nur noch Überschuss geladen. So kann auch bei geringerer Sonneneinstrahlung der ins Auto geladene Strom maximiert werden. | Hybrid | Überschuss |
| **reines Überschussladen** | Es wird nur geladen, wenn tatsächlich ein PV-Überschuss vorhanden ist. | Überschuss | |
| **Sofortladen** | Die Wallbox lädt dauerhaft, unabhängig von der PV-Erzeugung. | Sofortladen | |
| **Überschuss, über Nacht voll** | Überschussladen; bei unzureichender PV-Leistung wird auf Sofortladen umgeschaltet. Damit ist das Auto am nächsten Morgen auf jeden Fall voll. | Überschuss | Sofortladen |
| **Hybrid, über Nacht voll** | Hybridladen; bei unzureichender PV-Leistung wird auf Sofortladen umgeschaltet. | Hybrid | Sofortladen |
| **Manuell** | Die Automatik greift nicht ein und erlaubt eine dauerhafte manuelle Bedienung. | | |

Sofortladen bedeutet, dass keine Wallbox-Features aktiviert sind – die Wallbox lädt einfach ganz normal.

Beim Auswählen eines Automatikmodus wird der passende Lademodus sofort gesetzt. Ein Umschalten zwischen „über“ und „unter Schwelle“ erfolgt erst, wenn die Schwelle für die eingestellte Dauer ununterbrochen über- bzw. unterschritten wurde. Ist die PV-Leistung gerade nicht abrufbar, schaltet die Automatik nicht.

## Überschreiben der Automatik

Sobald ein Wallbox-Parameter von Hand geändert wird (Lademodus, Sperre, Überschussladen oder Hybridladestrom), schaltet sich die Automatik ab (Schalter **Automatik aktiv** geht aus) und deine manuelle Einstellung bleibt erhalten. Wechselt die Wallbox in den Zustand „Fahrzeug nicht verbunden“ (Auto wurde abgeklemmt), aktiviert sich die Automatik von selbst wieder, um den nächsten Ladevorgang zu steuern. Wer das nicht möchte, wählt den Automatikmodus **Manuell**. Wird **Automatik aktiv** von Hand eingeschaltet, wird der gewählte Modus sofort wieder angewendet.

---

## 📊 Entitäten

Die Integration legt ein Gerät **Energie Impuls** (Anlage) und je Wallbox ein Gerät **Energie Impuls Wallbox** an. Die Entitäts-IDs unten gelten für eine neue Einrichtung mit deutscher Oberfläche; bestehende Installationen behalten ihre bisherigen Entitäts-IDs.

### Anlage

| Entität | Typ | Beschreibung |
| :------ | :-- | :----------- |
| sensor.energie_impuls_pv_erzeugung | Sensor | Aktuelle PV-Erzeugung in kW |
| sensor.energie_impuls_netzeinspeisung | Sensor | Aktuelle Netzeinspeisung in kW |
| sensor.energie_impuls_batterie_ladung | Sensor | Aktuelle Batterieladung in kW |
| sensor.energie_impuls_haushalt | Sensor | Haushaltsverbrauch in kW |
| sensor.energie_impuls_batterie_ladezustand | Sensor | Batterieladestand in % |
| sensor.energie_impuls_solarproduktion_heute | Sensor | Solarproduktion heute in kWh |
| sensor.energie_impuls_batterie_ladung_heute | Sensor | Batterie-Ladung heute in kWh |
| sensor.energie_impuls_batterie_entladung_heute | Sensor | Batterie-Entladung heute in kWh |
| sensor.energie_impuls_solarproduktion_gestern | Sensor | Solarproduktion gestern in kWh |

### Wallbox

| Entität | Typ | Beschreibung |
| :------ | :-- | :----------- |
| sensor.energie_impuls_wallbox_status | Sensor | Aktueller Wallbox-Status als Text |
| sensor.energie_impuls_wallbox_status_kurz | Sensor | Gekürzter Status ohne „Fahrzeug“, z. B. für KNX (standardmäßig deaktiviert) |
| sensor.energie_impuls_wallbox_statuscode | Sensor | Numerischer Statuscode, Diagnose (standardmäßig deaktiviert) |
| sensor.energie_impuls_wallbox_ladeleistung | Sensor | Aktuelle Ladeleistung in kW |
| switch.energie_impuls_wallbox_sperre | Schalter | Sperrt oder entsperrt die Wallbox |
| switch.energie_impuls_wallbox_uberschussladen | Schalter | Schaltet das Überschussladen ein/aus |
| switch.energie_impuls_wallbox_automatik_aktiv | Schalter | Aktiviert oder deaktiviert die Ladeautomatik |
| select.energie_impuls_wallbox_lademodus | Auswahl | Lademodus: `immediate` (Sofortladen), `surplus` (reines Überschussladen), `hybrid` (Hybridladen), `locked` (nicht laden) |
| select.energie_impuls_wallbox_automatikmodus | Auswahl | Automatikmodus: `immediate`, `surplus`, `hybrid_automatic`, `surplus_overnight`, `hybrid_overnight`, `manual` |
| number.energie_impuls_wallbox_hybridladestrom | Zahl | Hybrid-Ladestrom in A (0 = aus, sonst 6–16 A) |

## 🔁 Datenaktualisierung

Die Integration fragt die Energie-Impuls-Cloud regelmäßig ab (`cloud_polling`):

| Daten | Intervall |
| :---- | :-------- |
| Live-Werte der Anlage und Wallbox-Status | alle 15 Sekunden |
| Tageswerte von heute | alle 5 Minuten |
| Tageswerte von gestern | alle 3 Stunden |
| Ladeautomatik | jede Minute |

Befehle an die Wallbox werden sofort gesendet und der neue Zustand direkt übernommen. Ist die Cloud nicht erreichbar, werden die Entitäten als „nicht verfügbar“ angezeigt und die Integration versucht es automatisch erneut.

## 💡 Anwendungsbeispiele

### Automatikmodus abends umstellen

```yaml
automation:
  - alias: "Wallbox: werktags über Nacht voll"
    triggers:
      - trigger: time
        at: "20:00:00"
    conditions:
      - condition: time
        weekday: [sun, mon, tue, wed, thu]
    actions:
      - action: select.select_option
        target:
          entity_id: select.energie_impuls_wallbox_automatikmodus
        data:
          option: hybrid_overnight
```

### Benachrichtigung bei vollem Speicher

```yaml
automation:
  - alias: "Speicher voll"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.energie_impuls_batterie_ladezustand
        above: 99
    actions:
      - action: notify.notify
        data:
          message: "Der Batteriespeicher ist voll – jetzt lohnt sich Überschussladen."
```

### Werte auf den KNX-Bus senden

knx.yaml:

```yaml
expose:
    - type: power
      entity_id: sensor.energie_impuls_pv_erzeugung
      address: "7/3/6"
      default: 0.0
    - type: string
      entity_id: sensor.energie_impuls_wallbox_status_kurz
      address: "7/3/15"
      default: ""
```

## ⚠️ Bekannte Einschränkungen

- Die Integration benötigt die Energie-Impuls-Cloud; eine lokale API gibt es nicht. Fällt die Cloud aus, sind keine Werte und keine Steuerung verfügbar.
- Es gibt keine Gesamt-Zählerstände, nur Tageswerte. Für das Energie-Dashboard eignen sich die „heute“-Sensoren.
- Der Hybridladestrom muss 0 (aus) oder mindestens 6 A betragen.
- Die Ladeautomatik läuft in Home Assistant. Ist Home Assistant aus, schaltet die Automatik nicht.
- Der Wechselrichter-Modus (Last zuerst aus Netz oder Batterie) ist über die API nicht steuerbar.

## 🩺 Fehlerbehebung

- **„Benutzername oder Passwort ist falsch“**: Prüfe die Zugangsdaten unter [energie-impuls.site](https://energie-impuls.site). Nach einer Passwortänderung erscheint in Home Assistant eine Aufforderung zur erneuten Anmeldung.
- **Entitäten „nicht verfügbar“**: Die Cloud ist nicht erreichbar oder antwortet fehlerhaft. Die Integration versucht es automatisch erneut; Details stehen im Log.
- **Die Automatik schaltet nicht**: Prüfe, ob **Automatik aktiv** eingeschaltet ist – jede manuelle Änderung an der Wallbox schaltet die Automatik ab. Im Modus „Manuell“ schaltet sie nie.
- **Debug-Log**: Unter **Einstellungen → Geräte & Dienste → Energie Impuls → ⋮ → Debug-Protokollierung aktivieren** oder per `configuration.yaml`:
  ```yaml
  logger:
    logs:
      custom_components.energie_impuls: debug
  ```
- **Diagnosedaten**: Unter **⋮ → Diagnosedaten herunterladen** kannst du die aktuellen Daten (ohne Zugangsdaten) für einen Bug-Report exportieren.

## 🗑️ Entfernen

1. **Einstellungen → Geräte & Dienste → Energie Impuls → ⋮ → Löschen**.
2. Bei Installation über den Marketplace: im Marketplace die Integration **Energie Impuls** entfernen; bei manueller Installation den Ordner `config/custom_components/energie_impuls/` löschen.
3. Home Assistant neu starten.

Wallboxen, die aus dem Konto entfernt wurden, verschwinden automatisch; verwaiste Geräte können außerdem auf der Geräteseite gelöscht werden.

## ⬆️ Upgrade auf Version 2.0

- Bestehende Entitäten, ihre IDs und ihre Historie bleiben erhalten (die interne Konfiguration wird automatisch migriert).
- **Breaking Change**: Die Zustände der Auswahl-Entitäten sind jetzt sprachunabhängige Schlüssel (z. B. `hybrid_automatic` statt `Hybridautomatik`, `surplus` statt `reines Überschussladen`). In der Oberfläche werden weiterhin die deutschen Bezeichnungen angezeigt, aber Automationen und Skripte, die auf die alten Texte prüfen oder sie setzen, müssen angepasst werden. Der gespeicherte Automatikmodus wird automatisch übernommen.
- Der Zustand „Fehler“ des Lademodus entfällt; unbekannte Zustände werden als „unbekannt“ angezeigt.
- Der Schalter **Automatik aktiv** wirkt jetzt tatsächlich: ist er aus, greift die Automatik nicht ein.
- „Solarproduktion gestern“ hat keine Statistik-Zustandsklasse mehr (es ist ein Tageswert, kein Zähler); die Tagessensoren von heute nutzen `total_increasing`, damit der Reset um Mitternacht korrekt erkannt wird. Home Assistant meldet ggf. einmalig ein Statistik-Problem, das in den Entwicklerwerkzeugen → Statistik behoben werden kann.

---

# TODO
- Solarprognose einbauen
   - Strombedarf Auto
   - Solarprognose
   - Automatisch Modus bestimmen, um morgen früh voll zu sein
- Warnung, wenn nicht mehr geladen wird, obwohl geladen werden sollte (Auto is auf Fehler gesprungen...)

# 🧑‍💻 Wünsche an Planville
- Bereitstellung der Gesamt-Zählerwerte über die API, um das HA Energie Dashboard auch ohne die unzuverlässige China Cloud nutzen zu können
- Zugriff auf den Wechselrichter, um den Modus einstellen zu können, ob Last zuerst aus dem Netz oder aus der Batterie genommen wird, um eine Schonfunktion für die Batterie zu bauen
- Eine lokale API, um den Umweg über das Internet unnötig zu machen
- Zugriff auf die API über einen festen Token

## 🧑‍💻 Mitwirken

Pull Requests, Bug Reports und Verbesserungsvorschläge sind willkommen. Tests und Typprüfung lokal ausführen:

```bash
pip install -r requirements_test.txt
mypy custom_components/energie_impuls
pytest --cov
```

---

## 📜 Lizenz

MIT License – siehe [LICENSE](LICENSE)
