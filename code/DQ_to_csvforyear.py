"""
Dieses Skript durchsucht NEU/input_dataformodell nach allen CSV-Dateien (außer p_profile*),
extrahiert aus jeder Datei die Spalten PARAMETER, OBJ_NAME und alle Jahresspalten (2016–2060)
und schreibt für jedes Jahr eine reduzierte Datei in NEU/MODEL/<jahr>/input/.

Zusätzlich wird für jedes Jahr ein Subset in NEU/MODEL_test/<jahr>/input/ erzeugt:
Hier werden nur Zeilen übernommen, bei denen OBJ_NAME einen der TEST_COUNTRIES (z.B. "AT", "DE")
als eigenständiges Element (getrennt durch _ oder -) enthält.

Filterlogik im MODEL_test:
- p_lines_*.csv Dateien: ALLE Länder-Teile müssen im TEST_COUNTRIES Set sein
  Grund: Eine Leitung verbindet zwei Knoten. z.B. AT_DE braucht beide (AT + DE).
         AT_CH würde aber CH in das Netzwerk bringen → wird gefiltert.
         Nur Leitungen innerhalb des TEST_COUNTRIES Sets bleiben → isoliertes Netzwerk.
  
- Alle anderen Dateien: MINDESTENS ein Länder-Präfix muss im Set sein
  → AT_GAS_PLANT_1 bleibt, DE_WIND_2 bleibt, CH_SOLAR_3 fällt raus.

    
Die Länderliste TEST_COUNTRIES ist oben im Skript anpassbar.

Beispiel-Dateien und Spalten:
-----------------------------------
1. p_node_electricity_demand.csv (im input_dataformodell):
   PARAMETER,OBJ_NAME,2016,2017,2018,...
   ELECTRICITY_DEMAND,AL,123,124,125,...
   ELECTRICITY_DEMAND,AT,234,235,236,...

2. Ausgabe: p_node_electricity_demand.csv (im Jahresordner):
   PARAMETER,OBJ_NAME,2016
   ELECTRICITY_DEMAND,AL,123
   ELECTRICITY_DEMAND,AT,234

3. Ausgabe (Subset): p_node_electricity_demand.csv in MODEL_test/<jahr>/input:
   Nur Zeilen mit OBJ_NAME, die einen der TEST_COUNTRIES enthalten

Benötigte Spalten:
- In jeder Quelldatei: "PARAMETER", "OBJ_NAME", mindestens eine Jahresspalte (z.B. "2016")

Typische Fehlerfälle:
- Fehlende Pflichtspalten → Datei wird übersprungen
- Keine Jahresspalten gefunden → Datei wird übersprungen
- Datei leer oder fehlerhaft → Datei wird übersprungen

Aufruf:
    python code/DQ_to_csvforyear.py
    -> schreibt nach NEU/MODEL

    python code/DQ_to_csvforyear.py MODEL_test
    -> schreibt nach NEU/MODEL_test (mit TEST_COUNTRIES-Filter)

Optional:
    MODEL MODEL_test       # beide Zielordner explizit angeben
    --source <Dateiname>   # nur eine bestimmte Datei verarbeiten
    --base-dir <Pfad>      # alternatives Projektverzeichnis
"""


print("Starte DQ_to_csvforyear.py ...")
from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path


FIXED_COLUMNS = ("PARAMETER", "OBJ_NAME")
EXCLUDED_PREFIX = "p_profile"
# Hier die Länderpräfixe für das Subset in MODEL_test einstellen
TEST_COUNTRIES = ["AT", "DE","A1","A2"]  # beliebig erweiterbar
# %%
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Split a wide input CSV into yearly CSV files under NEU/MODEL/<year>/input."
        )
    )
    parser.add_argument(
        "model_dirs",
        nargs="*",
        choices=("MODEL", "MODEL_test"),
        default=["MODEL"],
        help="Target directories to write (default: MODEL)",
    )
    parser.add_argument(
        "--source",
        help="Optional single CSV file name inside NEU/input_dataformodell",
    )
    parser.add_argument(
        "--base-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Project root directory (default: repository root)",
    )
    args, _unknown = parser.parse_known_args()
    return args


def get_year_columns(fieldnames: list[str]) -> list[str]:
    return [field for field in fieldnames if field.isdigit() and len(field) == 4]


def discover_source_files(source_dir: Path, single_source: str | None) -> list[Path]:
    if single_source:
        source_file = source_dir / single_source
        if not source_file.exists():
            raise FileNotFoundError(f"Quelldatei nicht gefunden: {source_file}")
        return [source_file]

    return sorted(
        path
        for path in source_dir.glob("*.csv")
        if not path.name.startswith(EXCLUDED_PREFIX)
    )



def write_year_file(rows: list[dict[str, str]], source_name: str, target_dir: Path, year: str, filter_countries: list[str] | None = None) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / source_name

    def obj_name_matches(obj: str, countries: list[str]) -> bool:
        # Split bei _ und -
        parts = re.split(r"[_-]", obj)
        
        # Für Leitungsdateien (p_lines_*): beide Enden müssen im TEST_COUNTRIES Set sein
        # z.B. AT_DE ok, AT_CH nicht ok, DE_FR nicht ok
        if source_name.startswith("p_lines_"):
            return all(part in countries for part in parts if part)
        else:
            # Für andere Dateien (Kraftwerke, Knoten, etc.): mind. ein Land-Präfix muss im Set sein
            # z.B. AT_GAS_PLANT ok, DE_WIND ok, CH_SOLAR nicht ok
            return any(part in countries for part in parts if part)

    # Für globale Dateien (ohne Länderkennungen) im MODEL_test nicht alles wegfiltern.
    # Nur filtern, wenn die Datei tatsächlich Länder-Zeilen hat (enthält eines der TEST_COUNTRIES)
    has_country_data = any(
        obj_name_matches(row.get("OBJ_NAME", ""), filter_countries if filter_countries else [])
        for row in rows
    ) if filter_countries else False
    apply_country_filter = has_country_data

    with target_file.open("w", encoding="utf-8", newline="") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=[*FIXED_COLUMNS, year])
        writer.writeheader()
        for row in rows:
            if apply_country_filter:
                obj = row.get("OBJ_NAME", "")
                if not obj_name_matches(obj, filter_countries):
                    continue
            writer.writerow({column: row[column] for column in (*FIXED_COLUMNS, year)})

    return target_file


def export_source_file(
    source_file: Path,
    base_dir: Path,
    model_dirs: list[str],
) -> dict[str, list[Path]]:
    with source_file.open("r", encoding="utf-8-sig", newline="") as infile:
        reader = csv.DictReader(infile)

        if reader.fieldnames is None:
            raise ValueError(f"CSV hat keine Kopfzeile: {source_file}")

        # Leere/Index-Spalten ignorieren
        valid_fieldnames = [f for f in reader.fieldnames if f and f.strip() and f.strip().lower() not in ("unnamed: 0", "")]
        
        missing_columns = [column for column in FIXED_COLUMNS if column not in valid_fieldnames]
        if missing_columns:
            raise ValueError(
                "Folgende Pflichtspalten fehlen in der Quelldatei "
                f"{source_file.name}: "
                + ", ".join(missing_columns)
            )

        year_columns = get_year_columns(valid_fieldnames)
        if not year_columns:
            raise ValueError(
                f"Keine Jahres-Spalten im Format YYYY gefunden: {source_file.name}"
            )

        # Rows lesen und auf valide Spalten filtern
        rows = []
        for row in reader:
            cleaned_row = {k: v for k, v in row.items() if k in valid_fieldnames}
            rows.append(cleaned_row)

    written_files: dict[str, list[Path]] = {model_dir: [] for model_dir in model_dirs}
    for year in year_columns:
        if "MODEL" in model_dirs:
            target_dir = base_dir / "NEU" / "MODEL" / year / "input"
            written_files["MODEL"].append(
                write_year_file(rows, source_file.name, target_dir, year)
            )
        if "MODEL_test" in model_dirs:
            target_dir_test = base_dir / "NEU" / "MODEL_test" / year / "input"
            written_files["MODEL_test"].append(
                write_year_file(
                    rows,
                    source_file.name,
                    target_dir_test,
                    year,
                    filter_countries=TEST_COUNTRIES,
                )
            )

    return written_files


def main() -> None:

    args = parse_args()
    base_dir = args.base_dir.resolve()
    source_dir = base_dir / "NEU" / "input_dataformodell"
    source_files = discover_source_files(source_dir, args.source)
    if not source_files:
        raise FileNotFoundError(f"Keine passenden CSV-Dateien gefunden in: {source_dir}")

    total_written = 0
    total_written_by_target = {model_dir: 0 for model_dir in args.model_dirs}
    for source_file in source_files:
        written_files_by_target = export_source_file(source_file, base_dir, args.model_dirs)
        file_total = sum(len(paths) for paths in written_files_by_target.values())
        total_written += file_total
        destination_parts = []
        for model_dir_name in args.model_dirs:
            written_count = len(written_files_by_target[model_dir_name])
            total_written_by_target[model_dir_name] += written_count
            destination_parts.append(
                f"{written_count} nach {base_dir / 'NEU' / model_dir_name}"
            )
        print(
            f"{source_file.name}: {file_total} Dateien geschrieben "
            f"({', '.join(destination_parts)})."
        )

    print(f"Export abgeschlossen: {len(source_files)} Quelldateien verarbeitet.")
    total_destination_parts = [
        f"{total_written_by_target[model_dir_name]} nach {base_dir / 'NEU' / model_dir_name}"
        for model_dir_name in args.model_dirs
    ]
    print(
        f"Insgesamt geschrieben: {total_written} Dateien "
        f"({', '.join(total_destination_parts)})."
    )
    print(f"Quelle: {source_dir}")


if __name__ == "__main__":
    main()
# %%
