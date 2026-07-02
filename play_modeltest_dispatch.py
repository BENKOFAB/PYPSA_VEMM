# %%

from pathlib import Path
import argparse
import logging
# %%

import pandas as pd
import pypsa
import matplotlib.pyplot as plt

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

# Community Standard Technology Colors
TECH_COLORS = {
    "gas": "#CD5C5C",          # indianred
    "coal": "#2F4F4F",         # darkslategray
    "lignite": "#8B4513",      # saddlebrown
    "nuclear": "#BA55D3",      # mediumorchid
    "solar": "#FFD700",        # gold
    "wind": "#40E0D0",         # turquoise (default)
    "wind_onshore": "#40E0D0", # turquoise
    "wind_offshore": "#008080", # teal
    "hydro": "#4169E1",        # royalblue
    "biomass": "#808000",      # olive
    "oil": "#CD853F",          # peru
    "battery": "#9ACD32",      # yellowgreen
    "phs": "#4169E1",          # royalblue (same as hydro)
    "geothermal": "#FF8C00",   # darkorange
    "hydrogen": "#87CEEB",     # skyblue
    "other": "#696969",        # dimgray
    "unknown": "#696969",      # dimgray
}

# Fuel to carrier mapping for CO2 tracking
FUEL_TO_CARRIER = {
    # Fossil fuels
    "GAS_PSV_FUEL": "gas",
    "GAS_NCG0_FUEL": "gas",
    "GAS_PEGN0_FUEL": "gas",
    "COAL_FUEL": "coal",
    "LIGNITE_FUEL": "lignite",
    "OIL_FUEL": "oil",
    # Biomass & waste
    "WASTE_BIOMASS_FUEL": "biomass",
    "BIOMASS_FUEL": "biomass",
    # Other
    "H2_FUEL": "hydrogen",
    "HYDROGEN_FUEL": "hydrogen",
}

# CO2 emissions by carrier (tCO2/MWh_th)
# todo das im datenkatalog aufnehmen
CO2_EMISSIONS = {
    # Fossil
    "gas": 0.20,
    "coal": 0.34,
    "lignite": 0.40,
    "oil": 0.28,
    # Zero-carbon
    "nuclear": 0.00,
    "biomass": 0.00,
    "wind": 0.00,
    "wind_onshore": 0.00,
    "wind_offshore": 0.00,
    "solar": 0.00,
    "hydro": 0.00,
    "geothermal": 0.00,
    "battery": 0.00,
    "phs": 0.00,
    "hydrogen": 0.00,
    "other": 0.00,
    "unknown": 0.00,
}

# Carrier-specific efficiency defaults
# Renewables / carriers without fuel → 1.0 (no thermal loss)
CARRIER_EFFICIENCY_DEFAULT = {
    # Thermal power plants
    "gas": 0.45,
    "coal": 0.38,
    "lignite": 0.35,
    "oil": 0.40,
    "nuclear": 0.33,
    "biomass": 0.35,
    # Renewables (no thermal loss)
    "wind": 1.00,
    "wind_onshore": 1.00,
    "wind_offshore": 1.00,
    "solar": 1.00,
    "hydro": 1.00,
    "geothermal": 0.80,
    # Storage
    "battery": 0.95,
    "phs": 0.80,
    # Other
    "hydrogen": 1.00,
    "other": 1.00,
    "unknown": 1.00,
}


# %%

def infer_carrier_from_objname(obj_name: str) -> str:
    """
    Inferiert Carrier aus OBJ_NAME Pattern wenn kein Fuel-Type vorhanden.
    
    Patterns erkennt:
        BATTERY → battery
        PUMPED_STORAGE, PHS → phs  
        RESERVOIR → hydro
        ROR → hydro (run-of-river)
        SOLAR → solar
        WIND_OFF, OFFSHORE → wind_offshore
        WIND_ON, ONSHORE, WIND → wind
        CCGT, OCGT, ENGINE → gas (thermal)
        COAL → coal
        NUCLEAR → nuclear
        OIL → oil
        LIGNITE → lignite
        BIOMASS, WASTE_BIOMASS → biomass
        GEOTH, GEOTHERMAL → geothermal
        H2, HYDROGEN → hydrogen
        load_shed → other
    """
    obj_upper = str(obj_name).upper()
    
    # Storage & Hydro (prüfe zuerst spezifischere Pattern)
    if "BATTERY" in obj_upper or "BATT" in obj_upper:
        return "battery"
    elif "PUMPED_STORAGE" in obj_upper or ("PHS" in obj_upper and "PUMP" not in obj_upper):
        return "phs"
    elif "RESERVOIR" in obj_upper:
        return "hydro"
    elif "ROR" in obj_upper:
        return "hydro"
    
    # Erneuerbare
    elif "SOLAR" in obj_upper:
        return "solar"
    elif "WIND_OFF" in obj_upper or "OFFSHORE" in obj_upper:
        return "wind_offshore"
    elif "WIND" in obj_upper or "WIND_ON" in obj_upper or "ONSHORE" in obj_upper:
        return "wind"
    
    # Fossil & Nuclear (prüfe nach Windmuster weil CCGT/OCGT auch WIND enthalten können)
    elif "CCGT" in obj_upper or "OCGT" in obj_upper or "ENGINE" in obj_upper or "GAS" in obj_upper:
        return "gas"
    elif "COAL" in obj_upper:
        return "coal"
    elif "NUCLEAR" in obj_upper:
        return "nuclear"
    elif "OIL" in obj_upper:
        return "oil"
    elif "LIGNITE" in obj_upper:
        return "lignite"
    
    # Biomasse
    elif "BIOMASS" in obj_upper or "WASTE" in obj_upper:
        return "biomass"
    
    # Sonstige
    elif "GEOTH" in obj_upper or "GEOTHERMAL" in obj_upper:
        return "geothermal"
    elif "H2" in obj_upper or "HYDROGEN" in obj_upper:
        return "hydrogen"
    elif "load_shed" in obj_name:
        return "other"
    
    else:
        return "other"

def read_param_table(input_dir: Path, filename: str, value_col: str):
    df = pd.read_csv(input_dir / filename, encoding="utf-8")
    return df[["OBJ_NAME", value_col]].rename(columns={value_col: "value"})


def validate_plant_data(
    plants: pd.DataFrame,
    source_dfs: dict[str, pd.DataFrame],
) -> None:
    """Validate merged plant data and report inconsistencies.

    Checks performed:
      - Cross-file OBJ_NAME consistency (which plants appear in some files but not others)
      - Zero-capacity plants that are not extendable
      - Suspicious efficiency values (e.g. > 1 for thermal carriers)
      - Unmapped fuel types
    """
    # --- Cross-file OBJ_NAME consistency ---
    all_obj_names: set[str] = set(plants["OBJ_NAME"])
    for label, df in source_dfs.items():
        src_names: set[str] = set(df["OBJ_NAME"].dropna().astype(str))
        missing_in_src = all_obj_names - src_names
        extra_in_src = src_names - all_obj_names
        if missing_in_src:
            logging.warning(
                "OBJ_NAME present in merged plants but missing in '%s': %s",
                label, ", ".join(sorted(missing_in_src)[:10])
            )
        if extra_in_src:
            logging.warning(
                "OBJ_NAME in '%s' but not merged into plants (merge key mismatch?): %s",
                label, ", ".join(sorted(extra_in_src)[:10])
            )

    # --- Zero-capacity, non-extendable plants ---
    zero_cap = plants.loc[
        (plants["p_nom"] <= 0) & (~plants.get("p_nom_extendable", pd.Series(False, index=plants.index)))
    ]
    if len(zero_cap) > 0:
        logging.warning(
            "%d plants with zero capacity and not extendable (will be skipped): %s",
            len(zero_cap),
            ", ".join(zero_cap["OBJ_NAME"].head(10).astype(str)),
        )

    # --- Suspicious efficiencies ---
    thermal_carriers = {"gas", "coal", "lignite", "oil", "nuclear", "biomass"}
    odd_eff = plants.loc[
        plants["carrier"].isin(thermal_carriers)
        & ((plants["efficiency"] > 0.7) | (plants["efficiency"] < 0.15))
    ]
    if len(odd_eff) > 0:
        logging.warning(
            "%d thermal plants with suspicious efficiency (outside 0.15-0.70): %s",
            len(odd_eff),
            ", ".join(
                f"{r.OBJ_NAME}={r.efficiency:.2f}"
                for r in odd_eff.head(10).itertuples()
            ),
        )

    # --- Unmapped fuel types ---
    unmapped = plants.loc[
        plants["fuel_type"].notna()
        & (~plants["fuel_type"].isin(FUEL_TO_CARRIER.keys()))
    ]["fuel_type"].unique()
    if len(unmapped) > 0:
        logging.warning("Unmapped fuel types: %s", list(unmapped))


# ---------------------------------------------------------------------------
# Network construction helpers (split from build_network)
# ---------------------------------------------------------------------------

def _load_input_tables(input_dir: Path, year: str):
    """Read all plant, line, demand, and availability CSV files.

    Returns a flat dict with all DataFrames.
    """
    tables: dict[str, pd.DataFrame] = {}

    # Plant tables
    tables["plants_at_node"] = read_param_table(input_dir, "p_plants_at_node.csv", year)
    tables["plants_capacity"] = read_param_table(input_dir, "p_plants_generation_capacity.csv", year)
    tables["plants_vom"] = read_param_table(input_dir, "p_plants_vom_generation.csv", year)
    tables["plants_cost_scalar"] = read_param_table(input_dir, "p_plants_cost_scalar.csv", year)
    tables["fuel_names"] = read_param_table(input_dir, "p_plants_primary_fuelname.csv", year)
    tables["plants_efficiency"] = read_param_table(input_dir, "p_plants_generation_efficiency.csv", year)
    tables["plants_p_nom_max"] = read_param_table(input_dir, "p_plants_max_installed_generation_capacity.csv", year)
    tables["plants_capital_cost"] = read_param_table(input_dir, "p_plants_annuity_buildcost_generation.csv", year)

    # Line tables
    tables["lines_from"] = read_param_table(input_dir, "p_lines_from.csv", year)
    tables["lines_to"] = read_param_table(input_dir, "p_lines_to.csv", year)
    tables["lines_cap"] = read_param_table(input_dir, "p_lines_maximum_electricity_flow.csv", year)

    # Profile tables
    tables["demand_profile_names"] = read_param_table(input_dir, "p_node_electricity_demand_profilname.csv", year)
    tables["demand_profiles"] = pd.read_csv(input_dir / "p_profile_electricity_demand.csv", encoding="utf-8")
    tables["avail_profile_names"] = read_param_table(input_dir, "p_plants_max_availibility_profilname.csv", year)
    tables["avail_profiles"] = pd.read_csv(input_dir / "p_profile_max_availibility.csv", encoding="utf-8")

    return tables


def _merge_plant_metadata(tables: dict[str, pd.DataFrame]):
    """Merge all p_plants_* DataFrames into a single plants table.

    Handles the _1 suffix workaround for p_plants_max_installed_generation_capacity.
    Returns (plants_df, p_nom_max_original_names).
    """
    plants = (
        tables["plants_at_node"]
        .rename(columns={"value": "bus"})
        .merge(
            tables["plants_capacity"].rename(columns={"value": "p_nom"}),
            on="OBJ_NAME", how="left",
        )
        .merge(
            tables["plants_vom"].rename(columns={"value": "vom"}),
            on="OBJ_NAME", how="left",
        )
        .merge(
            tables["plants_cost_scalar"].rename(columns={"value": "cost_scalar"}),
            on="OBJ_NAME", how="left",
        )
        .merge(
            tables["fuel_names"].rename(columns={"value": "fuel_type"}),
            on="OBJ_NAME", how="left",
        )
        .merge(
            tables["plants_efficiency"].rename(columns={"value": "efficiency"}),
            on="OBJ_NAME", how="left",
        )
    )

    # obj name von p_plants_max_installed_generation_capacity.csv AT_GAS_CCS_CCGT_NEW
    # in anderen aber AT_GAS_CCS_CCGT_NEW -> im datenkatalog zu reparieren
    # am besten  einen check aufbauen ob immer dieselben obj_names definiert werden
    plants_p_nom_max = tables["plants_p_nom_max"]
    plants_p_nom_max_original = set(plants_p_nom_max["OBJ_NAME"].astype(str))
    plants_p_nom_max["OBJ_NAME"] = plants_p_nom_max["OBJ_NAME"] + "_1"
    # to adapt when the datakatalog is fixed and the obj_names are consistent across all p_plants_*.csv files

    plants = plants.merge(
        plants_p_nom_max.rename(columns={"value": "p_nom_max"}),
        on="OBJ_NAME", how="left",
    )
    plants = plants.merge(
        tables["plants_capital_cost"].rename(columns={"value": "capital_cost"}),
        on="OBJ_NAME", how="left",
    )
    # im datenkatalog zu tun:
    #  NEU\MODEL_test\2040\input\p_plants_generation_efficiency.csv hat viel weniger technologien als die anderen p_plants_*.csv dateien.

    return plants, plants_p_nom_max_original


def _derive_plant_attributes(plants: pd.DataFrame) -> pd.DataFrame:
    """Derive carrier, efficiency, costs, and extendability for merged plants.

    Modifies plants in-place and returns it for chaining.
    """
    plants["p_nom"] = pd.to_numeric(plants["p_nom"], errors="coerce").fillna(0.0)
    plants["vom"] = pd.to_numeric(plants["vom"], errors="coerce").fillna(0.0)
    plants["cost_scalar"] = pd.to_numeric(
        plants["cost_scalar"], errors="coerce"
    ).fillna(1.0)

    # Carrier ableiten: Zuerst über fuel_type, dann über OBJ_NAME Pattern
    # Was ist ein Carrier?
    # Carrier am GENERATOR = Energieträger / Brennstoff (womit wird erzeugt?)
    #   → z.B. gas, coal, lignite, oil, nuclear, biomass
    #   → Hauptzweck: CO2-Tracking (co2_emissions tCO2/MWh_th)
    #   → Nebenzweck: Statistiken & Aggregation nach Technologie
    # Carrier am BUS = Energieform / Medium (was fließt durch das Netz?)
    #   → z.B. AC, DC, heat, hydrogen, gas
    #   → Hauptzweck: definiert den Sektor / welche Komponenten verbunden werden dürfen
    #   → Relevant erst bei Sektorkopplung (Strom + Wärme + H2 + Gas)
    # Für dieses Modell (reines Strommarktmodell, 1 Node/Land):
    #   → Generator-Carrier: werden gesetzt (CO2-Tracking)
    #   → Bus-Carrier:       nicht explizit gesetzt (nur AC, kein Multi-Sektor)
    plants["carrier"] = plants["fuel_type"].map(FUEL_TO_CARRIER)
    no_fuel_mask = plants["carrier"].isna()
    plants.loc[no_fuel_mask, "carrier"] = plants.loc[no_fuel_mask, "OBJ_NAME"].apply(infer_carrier_from_objname)
    plants["carrier"] = plants["carrier"].fillna("other")

    plants["efficiency"] = pd.to_numeric(plants["efficiency"], errors="coerce").fillna(
        plants["carrier"].map(CARRIER_EFFICIENCY_DEFAULT)
    ).fillna(1.0).clip(lower=0.1)
    #  ↑ doppeltes fillna falls carrier nicht im Dict → 1.0
    #                              ↑ clip verhindert Division by Zero
    # offenes todo eigentlich sollte fillna nie greifen, weil alle Carrier im Dict sind.

    plants["p_nom_max"] = pd.to_numeric(plants["p_nom_max"], errors="coerce").fillna(0.0)
    plants["capital_cost"] = pd.to_numeric(plants["capital_cost"], errors="coerce").fillna(0.0)
    plants["p_nom_extendable"] = plants["capital_cost"] > 0  # zubau erlaubt wenn es capitalKosten gibt

    # VOM values are often stored scaled (e.g. 2500 -> 25 EUR/MWh).
    # Keep this explicit so the toy dispatch remains interpretable.
    plants["marginal_cost"] = plants["vom"] * plants["cost_scalar"] / 100.0

    return plants


def _collect_buses(
    plants: pd.DataFrame,
    demand_profile_names: pd.DataFrame,
    lines_from: pd.DataFrame,
    lines_to: pd.DataFrame,
) -> list[str]:
    """Collect all unique bus names from plants, demand nodes, and lines."""
    line_buses = set(lines_from["value"].dropna().astype(str)).union(
        set(lines_to["value"].dropna().astype(str))
    )
    return sorted(
        set(plants["bus"].dropna().astype(str))
        .union(set(demand_profile_names["OBJ_NAME"].dropna().astype(str)))
        .union(line_buses)
    )


def _init_pypsa_network(buses: list[str], n_snapshots: int) -> pypsa.Network:
    """Create a PyPSA network with snapshots, carriers, and buses."""
    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(n_snapshots, name="snapshot"))
    n.snapshot_weightings.loc[:, :] = 8760 / n_snapshots

    for carrier, co2 in CO2_EMISSIONS.items():
        n.add("Carrier", carrier, co2_emissions=co2)

    for bus in buses:
        n.add("Bus", bus)

    return n


def _add_pypsa_links(
    n: pypsa.Network,
    lines_from: pd.DataFrame,
    lines_to: pd.DataFrame,
    lines_cap: pd.DataFrame,
) -> None:
    """Add interconnectors as PyPSA Links (vectorized)."""
    lines = lines_from.rename(columns={"value": "bus0"}).merge(
        lines_to.rename(columns={"value": "bus1"}), on="OBJ_NAME", how="inner"
    )
    lines = lines.merge(
        lines_cap.rename(columns={"value": "p_nom"}), on="OBJ_NAME", how="left"
    )
    lines["p_nom"] = pd.to_numeric(lines["p_nom"], errors="coerce").fillna(0.0)
    lines = lines.set_index("OBJ_NAME")

    n.madd(
        "Link",
        lines.index,
        bus0=lines["bus0"].astype(str),
        bus1=lines["bus1"].astype(str),
        p_nom=lines["p_nom"],
        p_min_pu=-1.0,
        p_max_pu=1.0,
        efficiency=1.0,
    )


def _add_pypsa_generators(
    n: pypsa.Network,
    plants: pd.DataFrame,
    avail_profile_names: pd.DataFrame,
    avail_profiles: pd.DataFrame,
    n_snapshots: int,
) -> None:
    """Add generators and attach availability time series (vectorized)."""
    # Filter to valid plants
    mask = (plants["p_nom"] > 0) | plants["p_nom_extendable"]
    valid = plants.loc[mask].copy()
    valid["OBJ_NAME"] = valid["OBJ_NAME"].astype(str)
    valid["bus"] = valid["bus"].astype(str)

    n.madd(
        "Generator",
        valid["OBJ_NAME"],
        bus=valid["bus"],
        p_nom=valid["p_nom"],
        p_nom_max=valid["p_nom_max"].fillna(valid["p_nom"]),
        p_nom_extendable=valid["p_nom_extendable"],
        capital_cost=valid["capital_cost"].fillna(0.0),
        marginal_cost=valid["marginal_cost"],
        carrier=valid["carrier"].fillna("unknown"),
        efficiency=valid["efficiency"].fillna(0.45),
    )

    # Attach availability profiles in bulk
    avail_map = dict(zip(avail_profile_names["OBJ_NAME"], avail_profile_names["value"]))
    avail_cols: list[str] = []
    avail_names: list[str] = []
    missing_profile: list[str] = []
    missing_col: list[str] = []

    for plant in valid["OBJ_NAME"]:
        profile_col = avail_map.get(plant)
        if profile_col is None:
            missing_profile.append(plant)
        elif profile_col not in avail_profiles.columns:
            missing_col.append(f"{profile_col} ({plant})")
        else:
            avail_names.append(plant)
            avail_cols.append(profile_col)

    for plant in missing_profile:
        logging.warning("No availability profile name defined for plant '%s'", plant)
    for msg in missing_col:
        logging.warning("Availability profile '%s' not found in profile CSV", msg)

    if avail_cols:
        p_max_pu = (
            avail_profiles[avail_cols]
            .iloc[:n_snapshots]
            .apply(pd.to_numeric, errors="coerce")
            .fillna(0.0)
        )
        p_max_pu.columns = avail_names
        n.generators_t.p_max_pu.loc[:, avail_names] = p_max_pu.to_numpy()


def _add_pypsa_load_shed(n: pypsa.Network, buses: list[str]) -> None:
    """Add high-cost fallback generators to avoid infeasibility (vectorized)."""
    names = [f"{bus}_load_shed" for bus in buses]
    n.madd(
        "Generator",
        names,
        bus=buses,
        p_nom=1e6,
        marginal_cost=10000.0,
        carrier="other",
    )


def _add_pypsa_loads(
    n: pypsa.Network,
    demand_profile_names: pd.DataFrame,
    demand_profiles: pd.DataFrame,
    n_snapshots: int,
) -> None:
    """Add loads and attach demand time series (vectorized)."""
    buses = list(n.buses.index)
    load_names = [f"{bus}_load" for bus in buses]
    n.madd("Load", load_names, bus=buses, p_set=0.0)

    # Attach demand profiles in bulk
    demand_map = dict(
        zip(demand_profile_names["OBJ_NAME"], demand_profile_names["value"])
    )
    demand_cols: list[str] = []
    demand_names: list[str] = []
    missing_demand: list[str] = []
    missing_col: list[str] = []

    for bus in buses:
        profile_col = demand_map.get(bus)
        if profile_col is None:
            missing_demand.append(bus)
        elif profile_col not in demand_profiles.columns:
            missing_col.append(f"{profile_col} ({bus})")
        else:
            demand_names.append(f"{bus}_load")
            demand_cols.append(profile_col)

    for bus in missing_demand:
        logging.warning("No demand profile name defined for bus '%s'", bus)
    for msg in missing_col:
        logging.warning("Demand profile '%s' not found in profile CSV", msg)

    if demand_cols:
        p_set = (
            demand_profiles[demand_cols]
            .iloc[:n_snapshots]
            .apply(pd.to_numeric, errors="coerce")
            .fillna(0.0)
        )
        p_set.columns = demand_names
        n.loads_t.p_set.loc[:, demand_names] = p_set.to_numpy()


def build_network(input_dir: Path, year: str, snapshots: int) -> pypsa.Network:
    """Build a PyPSA network from CSV input files.

    Orchestrates: load → merge → derive → validate → build → return.
    """
    # 1. Load all CSV tables
    tables = _load_input_tables(input_dir, year)

    # 2. Merge plant metadata
    plants, p_nom_max_original = _merge_plant_metadata(tables)

    # 3. Derive plant attributes (carrier, efficiency, costs, extendable)
    plants = _derive_plant_attributes(plants)

    # 4. Validate input data
    validate_plant_data(
        plants,
        source_dfs={
            "p_plants_at_node": tables["plants_at_node"],
            "p_plants_generation_capacity": tables["plants_capacity"],
            "p_plants_vom_generation": tables["plants_vom"],
            "p_plants_cost_scalar": tables["plants_cost_scalar"],
            "p_plants_primary_fuelname": tables["fuel_names"],
            "p_plants_generation_efficiency": tables["plants_efficiency"],
            "p_plants_max_installed_generation_capacity (original)": pd.DataFrame(
                {"OBJ_NAME": list(p_nom_max_original)}
            ),
            "p_plants_max_installed_generation_capacity (suffixed)": tables["plants_p_nom_max"],
            "p_plants_annuity_buildcost_generation": tables["plants_capital_cost"],
        },
    )

    # 5. Determine buses
    buses = _collect_buses(
        plants,
        tables["demand_profile_names"],
        tables["lines_from"],
        tables["lines_to"],
    )

    # 6. Compute n_snapshots
    n_snapshots = min(
        snapshots,
        len(tables["demand_profiles"]),
        len(tables["avail_profiles"]),
    )
    if n_snapshots < 1:
        raise ValueError("Keine Snapshots verfuegbar in Profil-Dateien.")

    # 7. Build base network
    n = _init_pypsa_network(buses, n_snapshots)

    # 8. Add components
    _add_pypsa_links(n, tables["lines_from"], tables["lines_to"], tables["lines_cap"])
    _add_pypsa_generators(
        n, plants, tables["avail_profile_names"], tables["avail_profiles"], n_snapshots,
    )
    _add_pypsa_load_shed(n, buses)
    _add_pypsa_loads(
        n, tables["demand_profile_names"], tables["demand_profiles"], n_snapshots,
    )

    return n

# %%
# ---------------------------------------------------------------------------
# Plotting helpers
# ---------------------------------------------------------------------------

def _get_colors(items, carriers: pd.Series | None = None) -> list[str]:
    """Map items to TECH_COLORS. If carriers is given, lookup each item's carrier first."""
    if carriers is not None:
        return [TECH_COLORS.get(carriers.get(g, "other"), "#696969") for g in items]
    return [TECH_COLORS.get(c, "#696969") for c in items]


def _save_figure(fig, output_dir: Path, filename: str, dpi: int = 150) -> None:
    """Apply tight_layout, save, and close a figure."""
    fig.tight_layout()
    fig.savefig(output_dir / filename, dpi=dpi)
    plt.close(fig)


def plot_results(n: pypsa.Network, output_dir: Path, country: str = "AT") -> None:
    """Generate all result plots after optimization and save as PNGs.

    Parameter:
        country: Länderkürzel (default: "AT"). z.B. "AT", "DE", "FR" ...
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    is_country = lambda idx: idx.str.startswith(f"{country}_") | (idx == country)    # Filter components by country
    gens_c = n.generators[n.generators.index.str.startswith(f"{country}_")]
    links_c = n.links[is_country(n.links.bus0) | is_country(n.links.bus1)]

    # -------------------------------------------------------------------------
    # 1. Dispatch Stack
    # -------------------------------------------------------------------------
    p_data = n.generators_t.p[gens_c.index]
    for groupby, suffix in [(gens_c.carrier, "carrier"), (gens_c.index, "generator")]:
        dispatch = p_data.T.groupby(groupby).sum().T
        colors = _get_colors(dispatch.columns, carriers=None if suffix == "carrier" else gens_c.carrier)
        fig, ax = plt.subplots(figsize=(12, 5))
        dispatch.plot.area(ax=ax, color=colors, alpha=0.8)
        ax.set_title(f"Dispatch Stack nach {suffix.capitalize()} ({country})")
        ax.set_xlabel("Snapshot"); ax.set_ylabel("MW")
        ax.legend(loc="upper right", fontsize=8)
        _save_figure(fig, output_dir, f"dispatch_stack_by_{suffix}_{country}.png")

    # -------------------------------------------------------------------------
    # 2. Strompreise je Bus
    # -------------------------------------------------------------------------
    prices_c = n.buses_t.marginal_price.loc[:, is_country(n.buses_t.marginal_price.columns)]
    fig, ax = plt.subplots(figsize=(12, 5))
    prices_c.plot(ax=ax)
    ax.set_title(f"Strompreise je Bus ({country})")
    ax.set_xlabel("Snapshot"); ax.set_ylabel("€/MWh")
    _save_figure(fig, output_dir, f"bus_prices_{country}.png")

    # -------------------------------------------------------------------------
    # 3. Interkonnektoren-Flüsse
    # -------------------------------------------------------------------------
    if not n.links_t.p0.empty and not links_c.empty:
        flow_cols = n.links_t.p0.columns[n.links_t.p0.columns.isin(links_c.index)]
        fig, ax = plt.subplots(figsize=(12, 5))
        n.links_t.p0[flow_cols].plot(ax=ax)
        ax.set_title(f"Interkonnektoren-Flüsse ({country})")
        ax.set_xlabel("Snapshot"); ax.set_ylabel("MW  (positiv = bus0→bus1)")
        ax.axhline(0, color="black", linewidth=0.5)
        _save_figure(fig, output_dir, f"link_flows_{country}.png")

    # -------------------------------------------------------------------------
    # 4. Investment-Ergebnisse
    # -------------------------------------------------------------------------
    invested = gens_c[gens_c.p_nom_extendable].copy()
    if not invested.empty:
        invested["p_nom_new"] = (
            n.generators.p_nom_opt[invested.index] - invested["p_nom"]
        ).clip(lower=0)
        inv_by_carrier = (
            invested.groupby(["bus", "carrier"])["p_nom_new"]
            .sum().unstack("carrier", fill_value=0)
        )
        fig, ax = plt.subplots(figsize=(10, 6))
        inv_by_carrier.plot.bar(ax=ax, stacked=True, color=_get_colors(inv_by_carrier.columns), alpha=0.8)
        ax.set_title(f"Zubau je Bus und Carrier ({country})")
        ax.set_ylabel("MW")
        plt.xticks(rotation=45, ha="right")
        _save_figure(fig, output_dir, f"investment_results_{country}.png")

    # -------------------------------------------------------------------------
    # 5. CO₂ nach Carrier / Generator
    # -------------------------------------------------------------------------
    co2_per_gen = gens_c.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    co2_base = (
        n.generators_t.p[gens_c.index]
        .clip(lower=0)
        .div(gens_c.efficiency)
        .multiply(co2_per_gen)
    )

    for groupby, suffix in [(gens_c.carrier, "carrier"), (gens_c.index, "generator")]:
        emissions = co2_base.T.groupby(groupby).sum().T.sum()
        colors = _get_colors(emissions.index, carriers=None if suffix == "carrier" else gens_c.carrier)
        fig, ax = plt.subplots(figsize=(10, 5))
        emissions.plot.bar(ax=ax, color=colors, alpha=0.8)
        ax.set_title(f"CO₂ nach {suffix.capitalize()} ({country})  (Total: {emissions.sum():.0f} tCO₂)")
        ax.set_ylabel("tCO₂"); ax.set_xlabel("")
        plt.xticks(rotation=45, ha="right")
        _save_figure(fig, output_dir, f"co2_by_{suffix}_{country}.png")

    logging.info("Plots gespeichert in: %s  (Land: %s)", output_dir, country)




def _print_summary_statistics(n: pypsa.Network, output_dir: Path) -> None:
    """Print key summary statistics after optimization and save to CSV."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # ---- Per-snapshot weighting (hours per snapshot) ----
    weight_hours = float(n.snapshot_weightings.iloc[0, 0])

    # ---- Generation by carrier (MWh) ----
    gen_by_carrier = (
        n.generators_t.p
        .clip(lower=0)
        .sum()
        .groupby(n.generators.carrier)
        .sum()
        .mul(weight_hours)
        .rename("Generation_MWh")
        .sort_values(ascending=False)
    )

    # ---- Total cost ----
    total_cost_variable = (
        n.generators_t.p.clip(lower=0) * n.generators.marginal_cost
    ).sum().sum() * weight_hours
    total_investment = (
        (n.generators.p_nom_opt - n.generators.p_nom).clip(lower=0)
        * n.generators.capital_cost
    ).sum()

    # ---- CO2 ----
    co2_per_gen = n.generators.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    co2_by_carrier = (
        n.generators_t.p.clip(lower=0)
        .div(n.generators.efficiency)
        .multiply(co2_per_gen)
        .sum()
        .groupby(n.generators.carrier)
        .sum()
        .rename("CO2_t")
        .sort_values(ascending=False)
    )

    # ---- Import/Export ----
    link_balance = n.links_t.p0.sum() - n.links_t.p1.sum()

    # ---- Average price (EUR/MWh) ----
    avg_price = float(n.buses_t.marginal_price.mean().mean())

    # ---- Print ----
    logging.info("========== Summary Statistics ==========")
    logging.info("Generation by carrier (MWh):\n%s", gen_by_carrier.to_string())
    logging.info("Total variable cost: %.2f EUR", total_cost_variable)
    logging.info("Total investment cost: %.2f EUR", total_investment)
    logging.info("Total system cost: %.2f EUR", total_cost_variable + total_investment)
    logging.info("CO2 by carrier (t):\n%s", co2_by_carrier.to_string())
    logging.info("Total CO2: %.0f t", co2_by_carrier.sum())
    logging.info("Net import/export per link:\n%s", link_balance.to_string())
    logging.info("Average electricity price: %.2f EUR/MWh", avg_price)
    logging.info("Load shed: %.2f MWh", float(n.generators_t.p.filter(like="_load_shed").sum().sum()))
    logging.info("========================================")

    # ---- Save to CSV ----
    summary = pd.DataFrame({
        "Generation_MWh": gen_by_carrier,
        "CO2_t": co2_by_carrier.reindex(gen_by_carrier.index, fill_value=0.0),
    })
    summary.to_csv(output_dir / "summary_statistics.csv", encoding="utf-8")
    logging.info("Summary statistics saved to: %s", output_dir / "summary_statistics.csv")


def main():
    logging.info("Start")
    parser = argparse.ArgumentParser(
        description="Playground dispatch from MODEL/MODEL_test input"
    )
    parser.add_argument(
        "--base", type=Path, default=Path("NEU"), help="Base directory (default: NEU)"
    )
    parser.add_argument(
        "--model-dir",
        type=str,
        default="MODEL_test",
        choices=["MODEL_test", "MODEL"],
        help="Input model folder",
    )
    parser.add_argument("--year", type=str, default="2040", help="Year folder")
    parser.add_argument("--snapshots", type=int, default=24, help="Number of snapshots")
    parser.add_argument(
        "--write-solver-debug-files",
        action="store_true",
        help="Write highs_debug.mps/.sol/.log for solver diagnostics",
    )
    # In Notebook/IPython contexts additional argv entries may be present.
    # parse_known_args keeps CLI behavior but ignores unrelated notebook args.
    args, _unknown = parser.parse_known_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    input_dir = args.base / args.model_dir / args.year / "input"
    if not input_dir.exists():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    logging.info("build model")
    n = build_network(input_dir=input_dir, year=args.year, snapshots=args.snapshots)
    n.sanitize()

    optimize_kwargs = {"include_objective_constant": False, "solver_name": "highs"}
    if args.write_solver_debug_files:
        optimize_kwargs.update(
            {
                "problem_fn": "highs_debug.mps",
                "solution_fn": "highs_debug.sol",
                "log_fn": "highs_debug.log",
            }
        )

    logging.info("optimize")
    status = n.optimize(**optimize_kwargs)

    output_dir = args.base / args.model_dir / args.year / "output"
    plot_results(n, output_dir, country="AT")
    plot_results(n, output_dir, country="DE")
    _print_summary_statistics(n, output_dir)

    has_kvl = any("Kirchhoff-Voltage-Law" in str(name) for name in n.model.constraints)
    logging.info("has KVL constraint: %s", has_kvl)
    logging.info("opt status raw: %s", status)
    logging.info("dispatch abs sum: %s", float(n.generators_t.p.fillna(0).abs().sum().sum()))
    logging.info(
        "load shed sum: %s",
        float(n.generators_t.p.filter(like="_load_shed").fillna(0).sum().sum()),
    )
    logging.info("objective value: %s", getattr(n.model, "objective_value", None))
    logging.info("Buses: %d | Links: %d | Generators: %d | Loads: %d | Snapshots: %d",
                 len(n.buses), len(n.links), len(n.generators), len(n.loads), len(n.snapshots))


if __name__ == "__main__":
    main()

