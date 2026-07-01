"""
Dieses Skript erzeugt für jedes Jahr und jeden Profiltyp 
(z.B. electricity_demand) die passenden
p_profile_Y.csv-Dateien in NEU/MODEL/<jahr>/input/ und NEU/MODEL_test/<jahr>/input/.

Vorgehen:
- Für jede Datei p_X_Y_profilname.csv im input_dataformodell und jedes Jahr:
    - Lese alle Profilnamen aus der Jahresspalte (z.B. AL_2040, AT_2040, ...).
    - Suche Profile-Datei: versuche zuerst p_profile_Y.csv, sonst p_profile_X_Y.csv.
    - Suche Lookup-Datei: versuche zuerst p_profile_Y_lookup.csv, sonst p_profile_X_Y_lookup.csv.
    - Suche in der Lookup-Datei alle Zeilen, bei denen colold einem der Profilnamen entspricht.
        - Beim Spalten-Matching in p_profile_*.csv werden '.' und '_' als gleich behandelt.
            Falls beide Varianten existieren, wird deterministisch die underscore-Variante bevorzugt.
    - Schreibe colold und colnew als p_profile_Y.csv in den jeweiligen Jahresordner.
        - Für MODEL_test: Filtere die Ausgabe auf jede step-te Zeile (default: 169 = 1h pro Woche).
            Bei Tagesprofilen (~300-400 Zeilen) wird stattdessen step // 24 verwendet
            (z.B. 169 -> 7, also ca. 53 Zeilen/Jahr).
        - Nach der Erstellung werden im MODEL_test-Ordner alle p_profile_*.csv eines Jahres
            auf gleiche Länge gebracht (Kürzung auf die minimale Zeilenzahl).

Beispiel-Dateien und Spalten:
-----------------------------------
1. p_node_electricity_demand_profilname.csv (im Jahresordner):
   PARAMETER,OBJ_NAME,2040
   ELECTRICITY_DEMAND_PROFILENAME,AL,AL_2040
   ELECTRICITY_DEMAND_PROFILENAME,AT,AT_2040
   ...

2. p_profile_electricity_demand_lookup.csv (im input_dataformodell):
   colold,colnew
   AL_2040,AL_2040
   AT_2040,AT_2040
   I2_2040,I2_2012
   ...

    Alternativ (wenn Lookup fehlt): Profile werden ohne Umbenennung übernommen
    (colold = colnew = profile_id).


3. p_profile_electricity_demand.csv (im input_dataformodell):
    Enthält die Profil-Zeitreihen für alle Profilnamen.
    Die Spalten werden nach dem Lookup umbenannt (z.B. AL_2040 → AL_2040, AT_2040 → AT_2040, I2_2012 → I2_2012).

4. Ausgabe: p_profile_electricity_demand.csv (im Jahresordner):
   AL_2040,AT_2040,I2_2040
   123,345,123
   123,234,2324
   
   Für MODEL_test (mit --step 169): nur jede 169. Zeile wird ausgegeben (um Testset klein zu halten).

Benötigte Spalten:
- In p_X_Y_profilname.csv: Spalte mit Jahreszahl (z.B. "2040")
- In p_profile_Y_lookup.csv (optional): "colold", "colnew"

Fallback-Verhalten:
- Lookup-Datei: erst p_profile_Y_lookup.csv, dann p_profile_X_Y_lookup.csv
- Lookup-Datei fehlt → Profile werden ohne Umbenennung verwendet (colold = colnew = profile_id)
- Profile-Datei: erst p_profile_Y.csv, dann p_profile_X_Y.csv
- Spalten-Matching: '.' und '_' werden als gleich behandelt; bei Mehrdeutigkeit wird '_' bevorzugt


Typische Fehlerfälle:
- Regex-Match auf Dateinamen schlägt fehl → Datei wird übersprungen
- Profile-Datei fehlt → Datei wird übersprungen
- Jahresspalte fehlt → Jahr wird übersprungen
- Keine passenden Profile gefunden → Statusmeldung

Aufruf:
    # Alle Jahre (2016-2060), nur MODEL
    python code/DQ_to_csvforyear_profiles.py

    # Nur 2040, nur MODEL
    python code/DQ_to_csvforyear_profiles.py --years 2040-2040

    # Nur MODEL_test mit jede 169. Zeile
    python code/DQ_to_csvforyear_profiles.py --model-dirs MODEL_test

    # Beide Zielordner explizit
    python code/DQ_to_csvforyear_profiles.py --model-dirs MODEL MODEL_test

    # Nur jede 500. Zeile für MODEL_test   (step funktioniert nur bei model_test!)
    python code/DQ_to_csvforyear_profiles.py --model-dirs MODEL_test --step 500

    # Nur 2040, nur MODEL_test
    python code/DQ_to_csvforyear_profiles.py --years 2040-2040 --model-dirs MODEL_test

       # Nur fuel_price-Profile, nur MODEL
    python code/DQ_to_csvforyear_profiles.py --only fuel_price

"""

# %%

print("Starte DQ_to_csvforyear_profiles.py ...")
# %%



from pathlib import Path
# %%

import pandas as pd
import re
import logging
import argparse
from itertools import product

print("Starte DQ_to_csvforyear_profiles.py ...")
# %%



"""
# besipielaufruf in einem interaktiven Notebook:
# Jahr und Datei
year = "2040"
profilname_file = input_dataformodell / "p_node_electricity_demand_profilname.csv"

# Funktionsaufruf
process_year_for_profilname_file(year, profilname_file, input_dataformodell, model_dir)

"""


def rename_profilename_files(search_dirs):
    """Benennt alle *_profilename.csv in *_profilname.csv um (in allen übergebenen Verzeichnissen)."""
    for directory in search_dirs:
        if not directory.exists():
            continue
        for f in directory.glob("*_profilename.csv"):
            new_name = f.parent / f.name.replace("_profilename.csv", "_profilname.csv")
            if not new_name.exists():
                f.rename(new_name)
                logging.info(f"Umbenannt: {f.name} → {new_name.name}")
            else:
                logging.info(f"Überspringe (existiert bereits): {new_name.name}")


def unify_profile_ids_in_csvs(input_dataformodell):
    """Ersetzt in allen relevanten CSVs im input_dataformodell Punkte durch Unterstriche in Profil-IDs/Spaltennamen."""
    import csv
    # Alle relevanten CSVs: p_*_profilname.csv, p_profile_*.csv, p_profile_*_lookup.csv
    patterns = [
        "p_*_*_profilname.csv",
        "p_profile_*.csv",
        "p_profile_*_lookup.csv",
    ]
    files = set()
    for pat in patterns:
        files.update(input_dataformodell.glob(pat))
    for f in files:
        try:
            df = pd.read_csv(f, encoding="utf-8")
        except Exception as e:
            logging.warning(f"Kann Datei nicht lesen: {f.name}: {e}")
            continue
        changed = False
        # Spaltennamen vereinheitlichen
        new_cols = [c.replace(".", "_") if isinstance(c, str) else c for c in df.columns]
        if new_cols != list(df.columns):
            df.columns = new_cols
            changed = True
        # Für Lookups: auch Werte in colold/colnew vereinheitlichen
        if f.name.endswith("_lookup.csv"):
            for col in ["colold", "colnew"]:
                if col in df.columns:
                    df[col] = df[col].astype(str).str.replace(".", "_", regex=False)
                    changed = True
        # Für profilname-Listen: Jahres-Spalte vereinheitlichen
        if f.name.endswith("_profilname.csv"):
            for col in df.columns:
                if col != "PARAMETER" and col != "OBJ_NAME":
                    df[col] = df[col].astype(str).str.replace(".", "_", regex=False)
                    changed = True
        # Für Profile: alle Spaltennamen sind schon behandelt
        if changed:
            # Backup anlegen
            f_bak = f.with_suffix(f.suffix + ".bak")
            f.rename(f_bak)
            df.to_csv(f, index=False, encoding="utf-8")
            logging.info(f"Profil-IDs vereinheitlicht (Punkte→Unterstriche): {f.name} (Backup: {f_bak.name})")
        else:
            logging.info(f"Keine Änderung nötig: {f.name}")


def parse_years(years_arg):
    """Parst Jahre aus Bereich (z.B. 2040-2050) oder Liste (z.B. 2040,2050)."""
    if "-" in years_arg:
        start, end = map(int, years_arg.split("-"))
        return [str(y) for y in range(start, end + 1)]
    return years_arg.split(",")


def first_existing_path(base_dir, candidate_names):
    """Gibt den ersten existierenden Pfad aus candidate_names zurück, sonst den ersten Kandidaten."""
    for name in candidate_names:
        candidate = base_dir / name
        if candidate.exists():
            return candidate
    return base_dir / candidate_names[0]


def get_profile_type_candidates(full_type):
    """Liefert Kandidaten fuer Profiltyp in Such-Prioritaet.


    - p_X_Y_profilname.csv -> zuerst p_profile_Y.csv, dann p_profile_X_Y.csv

    Beispiel:
    - full_type='node_electricity_demand' -> ['electricity_demand', 'node_electricity_demand']
    - full_type='fuel_price' -> ['price', 'fuel_price']
    """
    if "_" not in full_type:
        return [full_type]

    y_type = full_type.split("_", 1)[1]
    candidates = [y_type, full_type]
    # Reihenfolge erhalten, aber Duplikate vermeiden.
    return list(dict.fromkeys(candidates))


def setup_logging(log_file, years, model_dirs, step):
    """Konfiguriert Logging und schreibt Start-Informationen."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler()
        ],
        force=True
    )
    logging.info(f"Skript gestartet. Log-Datei: {log_file}")
    logging.info(f"Jahre: {years}")
    logging.info(f"Model-Verzeichnisse: {model_dirs}")
    logging.info(f"Schrittweite für MODEL_test: {step}")


def parse_cli_args(interactive_mode=False, interactive_argv=None):
    """Parst CLI-Argumente.

    interactive_mode=False: normale Kommandozeile (sys.argv)
    interactive_mode=True: nutzt interactive_argv (oder Defaults bei None)
    """
    parser = argparse.ArgumentParser(
        description="Erzeugt p_profile_Y.csv Dateien für Jahre und Profiltypen."
    )
    parser.add_argument(
        "--years",
        type=str,
        default="2016-2060",
        help="Jahre als Bereich (z.B. '2040-2040' für nur 2040) oder komma-separiert (z.B. '2040,2050'). Default: '2016-2060'"
    )
    parser.add_argument(
        "--model-dirs",
        nargs="+",
        choices=["MODEL", "MODEL_test"],
        default=["MODEL"],
        help="Model-Verzeichnisse (z.B. MODEL MODEL_test). Default: MODEL"
    )
    parser.add_argument(
        "--step",
        type=int,
        default=169,
        help="Schrittweite für Zeilen-Filterung in MODEL_test (z.B. 169 für jede 169. Zeile). Default: 169"
    )
    parser.add_argument(
        "--only",
        type=str,
        default=None,
        help="Nur Profilname-Dateien mit diesem Muster verarbeiten (z.B. 'fuel_price')."
    )

    if interactive_mode:
        return parser.parse_args(interactive_argv or [])
    return parser.parse_args()


def build_runtime_paths():
    """Liefert zentrale Basispfade für das Skript."""
    base_dir = Path(__file__).resolve().parent.parent
    input_dataformodell = base_dir / "NEU" / "input_dataformodell"
    log_file = base_dir / "DQ_to_csvforyear_profiles.log"
    return base_dir, input_dataformodell, log_file


def get_lookup_pairs(profile_ids, lookup_file):
    """Gibt Liste von (colold, colnew)-Paaren zurück.
    Mit Lookup: nur Einträge, deren colold in profile_ids vorkommt.
    Ohne Lookup: profile_ids direkt übernehmen (keine Umbenennung)."""
    if lookup_file.exists():
        df_lookup = pd.read_csv(lookup_file, encoding="utf-8")
        return [(row.colold, row.colnew) for _, row in df_lookup.iterrows() if row.colold in profile_ids]
    else:
        logging.info(f"  → Kein Lookup gefunden, verwende Profilnamen direkt (keine Umbenennung)")
        return [(pid, pid) for pid in sorted(profile_ids)]


def normalize_profile_id(profile_id):
    """Normalisiert Profil-IDs fuer robustes Matching ('.' und '_' gleich behandeln)."""
    return str(profile_id).replace(".", "_")


def resolve_source_column(source_id, profile_columns):
    """Ermittelt die Quellspalte fuer source_id.

    Prioritaet:
    1) Normalisierter Match ('.' <-> '_')
       Bei mehreren Treffern wird eine underscore-Variante bevorzugt.
    2) Falls keine Kandidaten existieren: kein Match.
    """
    normalized_target = normalize_profile_id(source_id)
    candidates = [col for col in profile_columns if normalize_profile_id(col) == normalized_target]
    if not candidates:
        return None

    if len(candidates) == 1:
        return candidates[0]

    underscore_candidates = [c for c in candidates if "." not in c]
    preferred = sorted(underscore_candidates or candidates)[0]
    logging.warning(
        f"Mehrdeutiger Profilname fuer '{source_id}': {candidates}. "
        f"Verwende deterministisch '{preferred}'."
    )
    return preferred


def write_profile_csv(lookup_pairs, profile_file, out_file, y_type, step=1, is_model_test=False):
    """Lädt p_profile_Y.csv, wählt Spalten laut lookup_pairs und schreibt die Ausgabe.
    
    Args:
        lookup_pairs: Liste von (colold, colnew)-Paaren
        profile_file: Pfad zur Profil-Datei
        out_file: Pfad zur Ausgabe-Datei
        y_type: Profiltyp
        step: Schrittweite für Zeilen-Filterung (nur für MODEL_test). Default: 1 (keine Filterung)
        is_model_test: Wenn True, wird jede step-te Zeile beibehalten
    """
    df_profile = pd.read_csv(profile_file, encoding="utf-8")
    profile_columns = list(df_profile.columns)

    resolved_pairs = []
    missing = []
    for colold, colnew in lookup_pairs:
        source_col = resolve_source_column(colnew, profile_columns)
        if source_col is None:
            missing.append(colnew)
        else:
            resolved_pairs.append((colold, source_col))

    if missing:
        logging.warning(f"Profile fehlen in p_profile_{y_type}.csv: {missing}")

    available_pairs = resolved_pairs
    if not available_pairs:
        logging.info("keine passenden Profile in p_profile-Datei gefunden.")
        return

    target_columns, source_columns = zip(*available_pairs)
    df_out = df_profile.loc[:, list(source_columns)].copy()
    df_out.columns = list(target_columns)
    
    # Für MODEL_test: nur jede step-te Zeile behalten.
    # Spezialfall Tagesprofile: bei ~300-400 Zeilen step nach Tagesauflösung umrechnen.
    # Formel: step // 24 (z.B. 169 -> 7).
    if is_model_test and step > 1:
        row_count = len(df_out)
        effective_step = step
        if 300 <= row_count <= 400:
            effective_step = max(1, step // 24)
            logging.info(
                f"Tagesprofil erkannt ({row_count} Zeilen): "
                f"verwende step={effective_step} statt step={step}"
            )
        else:
            logging.info(
                f"Stundenprofil erkannt ({row_count} Zeilen): "
                f"verwende step={effective_step}"
            )

        if effective_step > 1:
            df_out = df_out.iloc[::effective_step].reset_index(drop=True)
            logging.info(f"gefiltert auf jede {effective_step}. Zeile (MODEL_test)")
        else:
            logging.info("keine zeitliche Filterung (effective_step=1, MODEL_test)")
    
    df_out.to_csv(out_file, index=False, encoding="utf-8")
    logging.info(f"geschrieben ({len(df_out)} Zeitreihen-Zeilen, {len(df_out.columns)} Spalten).")


def process_year_for_profilname_file(year, profilname_file, input_dataformodell, model_dir, model_dir_name, step=1):
    # Dateinamen parsen, um Profiltyp (Y bzw. X_Y) abzuleiten.
    match = re.match(r"p_([a-zA-Z0-9_]+)_profilname\.csv", profilname_file.name)
    if not match:
        logging.info(f"Überspringe {profilname_file.name}: Regex-Match fehlgeschlagen.")
        return
    full_type = match.group(1)
    type_candidates = get_profile_type_candidates(full_type)

    # Profile-Datei mit Fallback suchen: p_profile_Y.csv -> p_profile_X_Y.csv.
    profile_file = first_existing_path(
        input_dataformodell,
        [f"p_profile_{candidate}.csv" for candidate in type_candidates],
    )
    if not profile_file.exists():
        logging.info(f"Überspringe {profilname_file.name}: Profile-Datei fehlt.")
        return

    # Zieltyp entspricht der gefundenen Profile-Datei (z.B. electricity_demand statt node_electricity_demand).
    y_type = profile_file.stem.replace("p_profile_", "", 1)

    year_input_dir = model_dir / year / "input"
    profilname_path = year_input_dir / profilname_file.name
    logging.info(f"Prüfe {profilname_file.name} für Jahr {year}")
    if not profilname_path.exists():
        logging.info(f"  → Datei fehlt im Jahresordner.")
        return

    # Profil-IDs aus der Jahresspalte lesen.
    df_profilname = pd.read_csv(profilname_path, encoding="utf-8")
    if year not in df_profilname.columns:
        logging.info(f"  → Jahresspalte {year} fehlt.")
        return
    profile_ids = set(df_profilname[year].dropna().astype(str))
    if not profile_ids:
        logging.info("  → Keine Profile gefunden.")
        return

    # Lookup-Datei mit Fallback suchen: p_profile_Y_lookup.csv -> p_profile_X_Y_lookup.csv.
    lookup_file = first_existing_path(
        input_dataformodell,
        [f"p_profile_{candidate}_lookup.csv" for candidate in type_candidates],
    )

    # colold/colnew-Mapping aus Lookup (oder Fallback ohne Umbenennung) laden.
    lookup_pairs = get_lookup_pairs(profile_ids, lookup_file)

    if lookup_pairs:
        out_file = year_input_dir / f"p_profile_{y_type}.csv"
        # Nur MODEL_test wird zeitlich ausgedünnt (step), MODEL bleibt vollständig.
        is_model_test = (model_dir_name == "MODEL_test")
        write_profile_csv(lookup_pairs, profile_file, out_file, y_type, step=step, is_model_test=is_model_test)
    else:
        logging.info("  → keine passenden Profile im Lookup gefunden.")


def harmonize_model_test_profile_lengths(base_dir, years):
    """Bringt p_profile_*.csv im MODEL_test-Jahresordner auf gleiche Zeilenzahl.

    Strategie: auf die minimale Zeilenzahl kürzen (kein Auffüllen mit synthetischen Werten).
    """
    model_test_root = base_dir / "NEU" / "MODEL_test"
    for year in years:
        year_input_dir = model_test_root / year / "input"
        if not year_input_dir.exists():
            continue

        profile_files = sorted(year_input_dir.glob("p_profile_*.csv"))
        if not profile_files:
            continue

        row_counts = {}
        for profile_file in profile_files:
            try:
                row_counts[profile_file] = len(pd.read_csv(profile_file, encoding="utf-8"))
            except Exception as exc:
                logging.warning(f"Konnte {profile_file.name} nicht lesen: {exc}")

        if not row_counts:
            continue

        min_rows = min(row_counts.values())
        max_rows = max(row_counts.values())

        if min_rows == max_rows:
            logging.info(
                f"MODEL_test {year}: alle p_profile-Dateien bereits gleich lang "
                f"({min_rows} Zeitreihen-Zeilen)."
            )
            continue

        logging.info(
            f"MODEL_test {year}: gleiche Länge erzwingen auf {min_rows} Zeitreihen-Zeilen "
            f"(vorher min={min_rows}, max={max_rows})."
        )

        for profile_file, row_count in row_counts.items():
            if row_count <= min_rows:
                continue

            df_profile = pd.read_csv(profile_file, encoding="utf-8")
            df_profile = df_profile.iloc[:min_rows].reset_index(drop=True)
            df_profile.to_csv(profile_file, index=False, encoding="utf-8")
            logging.info(
                f"  → gekürzt: {profile_file.name} von {row_count} auf {min_rows} Zeilen"
            )

# %%

def main():
    print("Starte DQ_to_csvforyear_profiles.py ...")

    # Argumente parsen (interactive_mode=True für Notebook/Debug)
    args = parse_cli_args(interactive_mode=False)

    # Beispiel interaktiv:
    # args = parse_cli_args(interactive_mode=True, interactive_argv=['--years', '2040-2040', '--step', '169'])

    # Jahre parsen
    years = parse_years(args.years)

    base_dir, input_dataformodell, log_file = build_runtime_paths()

    # Logging konfigurieren
    setup_logging(log_file, years, args.model_dirs, args.step)


    # Benenne *_profilename.csv → *_profilname.csv (input_dataformodell)
    #rename_profilename_files([input_dataformodell])

    # Vereinheitliche Profil-IDs (Punkte → Unterstriche) in allen relevanten CSVs
    #unify_profile_ids_in_csvs(input_dataformodell)

    #uncommented as its already done and not needed for every run,
    # but can be used to fix new files if needed


    # Finde alle *_profilname.csv im input_dataformodell nur einmal
    profilname_files = list(input_dataformodell.glob("p_*_*_profilname.csv"))
    
    # Filtere nach --only Muster, falls angegeben
    if args.only:
        profilname_files = [f for f in profilname_files if args.only in f.name]
        logging.info(f"Filter angewendet (--only {args.only}): {len(profilname_files)} Dateien")
    else:
        logging.info(f"{len(profilname_files)} Profilname-Dateien gefunden")

    total_tasks = len(args.model_dirs) * len(years) * len(profilname_files)
    logging.info(
        f"Starte Verarbeitung: {total_tasks} Kombinationen nach "
        f"{', '.join(str(base_dir / 'NEU' / model_dir_name) for model_dir_name in args.model_dirs)}"
    )

    # Verarbeite alle Kombinationen aus Model-Verzeichnis, Jahr und Profilname-Datei
    for index, (model_dir_name, year, profilname_file) in enumerate(
        product(args.model_dirs, years, profilname_files),
        start=1,
    ):
        model_dir = base_dir / "NEU" / model_dir_name
        logging.info(
            f"Fortschritt {index}/{total_tasks}: {model_dir_name} | Jahr {year} | {profilname_file.name}"
        )
        process_year_for_profilname_file(
            year,
            profilname_file,
            input_dataformodell,
            model_dir,
            model_dir_name,
            step=args.step,
        )

    # Optionaler Abschluss-Schritt nur fuer MODEL_test:
    # Alle Profil-Dateien eines Jahres auf gleiche Zeilenzahl kuerzen.
    if "MODEL_test" in args.model_dirs:
        harmonize_model_test_profile_lengths(base_dir, years)
    
    logging.info("Skript beendet.")

if __name__ == "__main__":
    main()

