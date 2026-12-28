#!/usr/bin/env python3
"""Prüft die Pfad-Reparatur: Laufwerkssuche, Paket-Metadaten auf fremden Pfaden, und was der
Reparaturlauf meldet.

Der Fehler vom 26.12.2026 (Multiboot): Modellordner und Pakete liegen auf einem externen
Laufwerk, das auf jedem System anders heißt (/mnt/media/HiSpeed vs. /media/HiSpeed). Repaturen
auf dem anderen System schrieben die Paket-Metadaten mit dessen Pfaden — zurück auf dem alten
System zeigten die Modelle ins Leere. Die Reparatur darf nicht beim Start passieren, sondern
nur auf dem Reparatiren-Kopf: Pfade umschreiben, wo die Dateien wirklich liegen, und die
Pete für dieses System neu bauen.

Geprüft wird in Tempordnern mit Kunststücken: kein echter Strata-Lauf, kein echtes Laufwerk.

Aufruf: python3 check_pfade.py
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import strata_io
import tuner

FEHLER = 0


def fund(text: str) -> None:
    global FEHLER
    FEHLER += 1
    print("  Fund:", text)


def main() -> int:
    # 1. Die Mountpunkte: echte Geräte ja, Netze und Sondermüll nein, die Wurzel nie.
    with tempfile.TemporaryDirectory(dir=str(Path(__file__).parent)) as trs:
        l1, l2 = Path(trs) / "HiSpeed", Path(trs) / "home"
        l1.mkdir(), l2.mkdir()
        ausgabe = "\n".join([
            f"{l1} /dev/sdb1 ext4",
            "/anders/HiSpeed /dev/sdc1 ext4",
            f"{l2} /dev/nvme0n1p2 ext4",
            f"/ {l2} ext4",
            "/srv/fern  //nas/freigabe cifs",
            "/run/extra tmpfs",
        ])
        found = [str(p) for p in strata_io._mount_ziele(ausgabe)]
        if str(l1) not in found or str(l2) not in found:
            fund(f"die echten Laufwerke fehlen: {found}")
        if any(p in found for p in ("/", "/srv/fern", "/run/extra", "/mnt/media/HiSpeed")):
            fund(f"Wurzel oder Netzlaufwerk wird durchsucht: {found}")

    with tempfile.TemporaryDirectory() as ordner:
        wurzel = Path(ordner)

        # 2. Paket-Metadaten auf fremden Pfaden: ein compat-Paket, das eine Datei eines
        #    anderen Systems (oder eines umgezogenen Ordners) referenziert.
        pack = wurzel / "packs" / "iq3_s"
        pack.mkdir(parents=True)
        (pack / "compat-bf16.json").write_text(json.dumps({
            "source": str(wurzel / "models" / "es-fehlt.gguf"),
            "rounding": "nearest-even",
            "tensors": [{"name": "blk.0.weight", "bytes": 1}],
        }), encoding="utf-8")
        heil = wurzel / "models"
        heil.mkdir(parents=True)
        (heil / "es-fehlt.gguf")  # fehlt absichtlich
        (pack / "index.txt").write_text("tensor 0 0 0\n", encoding="utf-8")

        # 3. Eine Config mit vollständigen Pins — daneben das fremde Paket. Eine zweite
        #    Config mit echter Lücke — die meldet nur Download, kein Paketneubau.
        (heil / "da.gguf").write_bytes(b"x" * 10)
        config = wurzel / "strata-test.json"
        config.write_text(json.dumps({
            "args": ["--pack", str(pack), "--native", str(heil / "da.gguf")],
        }), encoding="utf-8")
        lucke = wurzel / "strata-test2.json"
        lucke.write_text(json.dumps({
            "args": ["--native", str(wurzel / "models" / "es-fehlt.gguf"),
                     "--cache", str(wurzel / "cache" / "exp-cache.bin")],
        }), encoding="utf-8")
        grund = strata_io._dateien_eines_modells

        def dateien(name):
            if name == "test":
                return [config]
            if name == "test2":
                return [config, lucke]
            return []
        strata_io._dateien_eines_modells = dateien
        try:
            stand = strata_io.pack_ausstaende("test")
            if list(stand) != [str(pack)]:
                fund(f"das fremde Paket wird nicht erkannt: {list(stand)}")
            if str(wurzel / "models" / "es-fehlt.gguf") not in (stand.get(str(pack)) or []):
                fund(f"die fremde Referenz fehlt: {stand}")

            # 4. Die prüfende Auskunft: fehlende Pins und fremde Pakete, ohne Suche.
            probe = strata_io.pfad_pruefung("test2")
            if str(wurzel / "models" / "es-fehlt.gguf") not in probe["fehlend"]:
                fund(f"der fehlende Pin fällt nicht auf: {probe['fehlend']}")
            if any("exp-cache" in f for f in probe["fehlend"]):
                fund(f"der Laufzeit-Cache gilt als fehlend: {probe['fehlend']}")
            if not probe["packs"]:
                fund("das fremde Paket bleibt in der Prüfung still")

            # 5. Der Reparaturlauf: Pfade umschreiben, Paket neu bauen, Meldung stimmt.
            #    Der prepare-Weg kennt die Familie nicht — der volle Setup-Lauf aus den
            #    Dateien muss es richten.
            angwandt: dict = {}

            def pfad_anwenden(name, *, suche=None):
                angwandt["name"] = name
                return {"geaendert": 2, "dateien": []}
            grund_anwenden = strata_io.pfad_anwenden
            grund_plan = strata_io.pfad_wiederherstellung
            grund_neubau = strata_io.pack_neubau
            grund_setup = strata_io.setup_ordner_einrichten
            grund_ordner = strata_io._modell_ordner
            strata_io.pfad_anwenden = pfad_anwenden
            strata_io.pfad_wiederherstellung = lambda name, suche=None: [
                {"datei": str(config), "alt": str(wurzel / "models" / "es-fehlt.gguf"),
                 "neu": str(heil / "da.gguf"), "art": "datei", "kandidaten": []}]
            strata_io.pack_neubau = (lambda ordner, gguf, familie="", modell="",
                                     timeout=14400: (2, "cannot prepare"))
            strata_io.setup_ordner_einrichten = (lambda familie, modell, gguf,
                                                 timeout=14400: (0, "fertig"))
            strata_io._modell_ordner = lambda name: str(heil)
            grund_refresh = tuner.models_refresh
            grund_info = tuner.reparat_info
            tuner.models_refresh = lambda *a, **kw: None
            tuner.reparat_info = lambda name: {"familie": "qwen", "modell": "IQ3_S"}
            try:
                bericht = tuner.model_reparatur("test")
                if angwandt.get("name") != "test":
                    fund("die Pfadkorrektur läuft nicht")
                if not any("rebuilt for this machine" in m for m in bericht["meldungen"]):
                    fund(f"der Paketneubau fehlt in der Meldung: {bericht['meldungen']}")
                # 6. Echte Lücke: kein Paketneubau, kein Download — der Knopf meldet ihn nur.
                bericht2 = tuner.model_reparatur("test2")
                if not any("truly missing" in m for m in bericht2["meldungen"]):
                    fund(f"die echte Lücke bleibt ungemeldet: {bericht2['meldungen']}")
                if any("pack rebuilt" in m for m in bericht2["meldungen"]):
                    fund("bei fehlenden Dateien wird das Paket trotzdem neu gebaut")
            finally:
                strata_io.pfad_anwenden = grund_anwenden
                strata_io.pfad_wiederherstellung = grund_plan
                strata_io.pack_neubau = grund_neubau
                strata_io.setup_ordner_einrichten = grund_setup
                strata_io._modell_ordner = grund_ordner
                tuner.models_refresh = grund_refresh
                tuner.reparat_info = grund_info
        finally:
            strata_io._dateien_eines_modells = grund

    print(f"Fehler: {FEHLER}")
    return 1 if FEHLER else 0


if __name__ == "__main__":
    raise SystemExit(main())
