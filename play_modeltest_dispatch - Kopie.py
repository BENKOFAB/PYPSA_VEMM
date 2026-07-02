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


def build_network(input_dir: Path, year: str, snapshots: int) -> pypsa.Network:
    """Build a PyPSA network from CSV input files."""

    # -------------------------------------------------------------------------
    # Core tables
    # -------------------------------------------------------------------------
    plants_at_node = read_param_table(input_dir, "p_plants_at_node.csv", year)
    plants_capacity = read_param_table(
        input_dir, "p_plants_generation_capacity.csv", year
    )
    plants_vom = read_param_table(input_dir, "p_plants_vom_generation.csv", year)
    plants_cost_scalar = read_param_table(input_dir, "p_plants_cost_scalar.csv", year)
    fuel_names = read_param_table(input_dir, "p_plants_primary_fuelname.csv", year)
    plants_efficiency = read_param_table(input_dir, "p_plants_generation_efficiency.csv", year)
    plants_p_nom_max = read_param_table(input_dir, "p_plants_max_installed_generation_capacity.csv", year)
    plants_capital_cost = read_param_table(input_dir, "p_plants_annuity_buildcost_generation.csv", year)

    lines_from = read_param_table(input_dir, "p_lines_from.csv", year)
    lines_to = read_param_table(input_dir, "p_lines_to.csv", year)
    lines_cap = read_param_table(
        input_dir, "p_lines_maximum_electricity_flow.csv", year
    )

    demand_profile_names = read_param_table(
        input_dir, "p_node_electricity_demand_profilname.csv", year
    )
    demand_profiles = pd.read_csv(
        input_dir / "p_profile_electricity_demand.csv", encoding="utf-8"
    )

    avail_profile_names = read_param_table(
        input_dir, "p_plants_max_availibility_profilname.csv", year
    )
    avail_profiles = pd.read_csv(
        input_dir / "p_profile_max_availibility.csv", encoding="utf-8"
    )

    n_snapshots = min(snapshots, len(demand_profiles), len(avail_profiles))
    if n_snapshots < 1:
        raise ValueError("Keine Snapshots verfuegbar in Profil-Dateien.")

    # -------------------------------------------------------------------------
    # Merge plant metadata
    # -------------------------------------------------------------------------
    plants = plants_at_node.rename(columns={"value": "bus"}).merge(
        plants_capacity.rename(columns={"value": "p_nom"}), on="OBJ_NAME", how="left"
    )
    plants = plants.merge(
        plants_vom.rename(columns={"value": "vom"}), on="OBJ_NAME", how="left"
    )
    plants = plants.merge(
        plants_cost_scalar.rename(columns={"value": "cost_scalar"}),
        on="OBJ_NAME",
        how="left",
    )
    plants = plants.merge(
        fuel_names.rename(columns={"value": "fuel_type"}),
        on="OBJ_NAME",
        how="left",
    )
    plants = plants.merge(
        plants_efficiency.rename(columns={"value": "efficiency"}),
        on="OBJ_NAME",
        how="left",
    )

    #obj name von p_plants_max_installed_generation_capacity.csv AT_GAS_CCS_CCGT_NEW 
    # in anderen aber AT_GAS_CCS_CCGT_NEW -> im datenkatalog zu reparieren 
    # am besten  einen check aufbauen ob immer dieselben obj_names definiert werden 
    plants_p_nom_max_original = set(plants_p_nom_max["OBJ_NAME"].astype(str))
    plants_p_nom_max["OBJ_NAME"] = plants_p_nom_max["OBJ_NAME"] + "_1"
    # to adapt when the datakatalog is fixed and the obj_names are consistent across all p_plants_*.csv files

    plants = plants.merge(
        plants_p_nom_max.rename(columns={"value": "p_nom_max"}),
        on="OBJ_NAME",
        how="left",
    )
    plants = plants.merge(
        plants_capital_cost.rename(columns={"value": "capital_cost"}),
        on="OBJ_NAME",
        how="left",
    )
    # im datenkatalog zu tun:
    #  NEU\MODEL_test\2040\input\p_plants_generation_efficiency.csv hat viel weniger technologien als die anderen p_plants_*.csv dateien.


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
    # Für Generatoren ohne Fuel (ROR, Solar, Wind, etc): aus OBJ_NAME ableiten
    no_fuel_mask = plants["carrier"].isna()
    plants.loc[no_fuel_mask, "carrier"] = plants.loc[no_fuel_mask, "OBJ_NAME"].apply(infer_carrier_from_objname)
    # Fallback für alles übrige
    plants["carrier"] = plants["carrier"].fillna("other")


    plants["efficiency"] = pd.to_numeric(plants["efficiency"], errors="coerce").fillna(
        plants["carrier"].map(CARRIER_EFFICIENCY_DEFAULT)
    ).fillna(1.0).clip(lower=0.1)
    plants["p_nom_max"] = pd.to_numeric(plants["p_nom_max"], errors="coerce").fillna(0.0)
    plants["capital_cost"] = pd.to_numeric(plants["capital_cost"], errors="coerce").fillna(0.0)

    plants["p_nom_extendable"] = plants["capital_cost"] > 0
   #zubau erlaubt wenn es capitalKosten gibt 
   

    #  ↑ doppeltes fillna falls carrier nicht im Dict → 1.0
    #                              ↑ clip verhindert Division by Zero
    # offenes todo eigentlich sollte fillna nie greifen, weil alle Carrier im Dict sind.



    # -------------------------------------------------------------------------
    # Validate input data before building the network
    # -------------------------------------------------------------------------
    validate_plant_data(
        plants,
        source_dfs={
            "p_plants_at_node": plants_at_node,
            "p_plants_generation_capacity": plants_capacity,
            "p_plants_vom_generation": plants_vom,
            "p_plants_cost_scalar": plants_cost_scalar,
            "p_plants_primary_fuelname": fuel_names,
            "p_plants_generation_efficiency": plants_efficiency,
            "p_plants_max_installed_generation_capacity (original)": pd.DataFrame(
                {"OBJ_NAME": list(plants_p_nom_max_original)}
            ),
            "p_plants_max_installed_generation_capacity (suffixed)": plants_p_nom_max,
            "p_plants_annuity_buildcost_generation": plants_capital_cost,
        },
    )

    # VOM values are often stored scaled (e.g. 2500 -> 25 EUR/MWh).
    # Keep this explicit so the toy dispatch remains interpretable.
    plants["marginal_cost"] = plants["vom"] * plants["cost_scalar"] / 100.0

    # -------------------------------------------------------------------------
    # Busse bestimmen
    # -------------------------------------------------------------------------

    line_buses = set(lines_from["value"].dropna().astype(str)).union(
        set(lines_to["value"].dropna().astype(str))
    )
    buses = sorted(
        set(plants["bus"].dropna().astype(str))
        .union(set(demand_profile_names["OBJ_NAME"].dropna().astype(str)))
        .union(line_buses)
    )

    # -------------------------------------------------------------------------
    # Network aufbauen
    # -------------------------------------------------------------------------
    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(n_snapshots, name="snapshot"))
    n.snapshot_weightings.loc[:, :] = 8760 / n_snapshots


    # Add carriers with CO2 emissions
    for carrier, co2 in CO2_EMISSIONS.items():
        n.add("Carrier", carrier, co2_emissions=co2)

    for bus in buses:
        n.add("Bus", bus)

    # -------------------------------------------------------------------------
    # Add interconnectors as Links 
    # -------------------------------------------------------------------------
   
    lines = lines_from.rename(columns={"value": "bus0"}).merge(
        lines_to.rename(columns={"value": "bus1"}), on="OBJ_NAME", how="inner"
    )
    lines = lines.merge(
        lines_cap.rename(columns={"value": "p_nom"}), on="OBJ_NAME", how="left"
    )
    lines["p_nom"] = pd.to_numeric(lines["p_nom"], errors="coerce").fillna(0.0)

    for _, row in lines.iterrows():
        n.add(
            "Link",
            row["OBJ_NAME"],
            bus0=str(row["bus0"]),
            bus1=str(row["bus1"]),
            p_nom=float(row["p_nom"]),
            p_min_pu=-1.0,
            p_max_pu=1.0,
            efficiency=1.0,
        )

    # -------------------------------------------------------------------------
    # Add generators and availability time series.
    # -------------------------------------------------------------------------
    avail_map = dict(zip(avail_profile_names["OBJ_NAME"], avail_profile_names["value"]))
    for _, row in plants.iterrows():
        #row = plants.iloc[0]
        plant = str(row["OBJ_NAME"])
        bus = str(row["bus"])
        p_nom = float(row["p_nom"])

        if p_nom <= 0 and not bool(row["p_nom_extendable"]):
            # Skip generators with no capacity and not extendable
            continue

        n.add(
            "Generator",
            plant,
            bus=bus,
            p_nom=p_nom,
            p_nom_max=float(row["p_nom_max"]) if pd.notna(row["p_nom_max"]) else p_nom,
            p_nom_extendable=bool(row["p_nom_extendable"]),
            capital_cost=float(row["capital_cost"]) if pd.notna(row["capital_cost"]) else 0.0,
            marginal_cost=float(row["marginal_cost"]),
            carrier=str(row["carrier"]) if pd.notna(row["carrier"]) else "unknown",
            efficiency=float(row["efficiency"]) if pd.notna(row["efficiency"]) else 0.45,
        )

        profile_col = avail_map.get(plant)
        if profile_col is None:
            logging.warning("No availability profile name defined for plant '%s'", plant)
        elif profile_col not in avail_profiles.columns:
            logging.warning(
                "Availability profile '%s' for plant '%s' not found in profile CSV",
                profile_col, plant,
            )
        else:
            n.generators_t.p_max_pu.loc[:, plant] = (
                pd.to_numeric(
                    avail_profiles[profile_col].iloc[:n_snapshots], errors="coerce"
                )
                .fillna(0.0)
                .to_numpy()
            )

    # Add a high-cost fallback to avoid infeasibility during exploration.
    for bus in buses:
        n.add(
            "Generator",
            f"{bus}_load_shed",
            bus=bus,
            p_nom=1e6,
            marginal_cost=10000.0,
            carrier="other",
        )

    # -------------------------------------------------------------------------
    # Lasten mit Zeitreihen
    # -------------------------------------------------------------------------

    demand_map = dict(
        zip(demand_profile_names["OBJ_NAME"], demand_profile_names["value"])
    )
    for bus in buses:
        n.add("Load", f"{bus}_load", bus=bus, p_set=0.0)
        profile_col = demand_map.get(bus)
        if profile_col is None:
            logging.warning("No demand profile name defined for bus '%s'", bus)
        elif profile_col not in demand_profiles.columns:
            logging.warning(
                "Demand profile '%s' for bus '%s' not found in profile CSV",
                profile_col, bus,
            )
        else:
            n.loads_t.p_set.loc[:, f"{bus}_load"] = (
                pd.to_numeric(
                    demand_profiles[profile_col].iloc[:n_snapshots], errors="coerce"
                )
                .fillna(0.0)
                .to_numpy()
            )

    return n

# %%
def plot_results(n: pypsa.Network, output_dir: Path, country: str = "AT") -> None:
    """
    Erstellt alle Ergebnis-Plots nach der Optimierung.
    Speichert PNGs in output_dir.

    Parameter:
        country: Länderkürzel für alle Plots (default: "AT")
                 z.B. "AT", "DE", "FR" ...
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Generatoren + Busse auf gewähltes Land filtern
    gens_country  = n.generators[n.generators.index.str.startswith(f"{country}_")]
    buses_country = n.buses[n.buses.index.str.startswith(f"{country}_") | (n.buses.index == country)]
    links_country = n.links[
        n.links.bus0.str.startswith(f"{country}_") | (n.links.bus0 == country) |
        n.links.bus1.str.startswith(f"{country}_") | (n.links.bus1 == country)
    ]

    # -------------------------------------------------------------------------
    # 1. Dispatch Stack
    # -------------------------------------------------------------------------
    dispatch_configs = [
        {
            "groupby":  gens_country.carrier,
            "data":     n.generators_t.p[gens_country.index],
            "title":    f"Dispatch Stack nach Carrier ({country})",
            "filename": f"dispatch_stack_by_carrier_{country}.png",
        },
        {
            "groupby":  gens_country.index,
            "data":     n.generators_t.p[gens_country.index],
            "title":    f"Dispatch Stack nach Generator ({country})",
            "filename": f"dispatch_stack_by_generator_{country}.png",
        },
    ]

    for cfg in dispatch_configs:
        dispatch = (
            cfg["data"]
            .T
            .groupby(cfg["groupby"])
            .sum()
            .T
        )
        # Get colors: Carrier-basiert wenn nach Carrier grouped, sonst Generator-Carrier
        if cfg["groupby"].name == "carrier":
            colors = [TECH_COLORS.get(c, "#696969") for c in dispatch.columns]
        else:
            colors = [TECH_COLORS.get(n.generators.loc[g, "carrier"], "#696969") 
                      for g in dispatch.columns]
        
        fig, ax = plt.subplots(figsize=(12, 5))
        dispatch.plot.area(ax=ax, color=colors, alpha=0.8)
        ax.set_title(cfg["title"])
        ax.set_xlabel("Snapshot")
        ax.set_ylabel("MW")
        ax.legend(loc="upper right", fontsize=8)
        plt.tight_layout()
        plt.savefig(output_dir / cfg["filename"], dpi=150)
        plt.close()

    # -------------------------------------------------------------------------
    # 2. Strompreise je Bus
    # -------------------------------------------------------------------------
    prices_country = n.buses_t.marginal_price[
        n.buses_t.marginal_price.columns[
            n.buses_t.marginal_price.columns.str.startswith(f"{country}_") |
            (n.buses_t.marginal_price.columns == country)
        ]
    ]
    fig, ax = plt.subplots(figsize=(12, 5))
    prices_country.plot(ax=ax)
    ax.set_title(f"Strompreise je Bus ({country})")
    ax.set_xlabel("Snapshot")
    ax.set_ylabel("€/MWh")
    plt.tight_layout()
    plt.savefig(output_dir / f"bus_prices_{country}.png")
    plt.close()

    # -------------------------------------------------------------------------
    # 3. Interkonnektoren-Flüsse
    # -------------------------------------------------------------------------
    if not n.links_t.p0.empty and not links_country.empty:
        links_country_cols = n.links_t.p0.columns[n.links_t.p0.columns.isin(links_country.index)]
        fig, ax = plt.subplots(figsize=(12, 5))
        n.links_t.p0[links_country_cols].plot(ax=ax)
        ax.set_title(f"Interkonnektoren-Flüsse ({country})")
        ax.set_xlabel("Snapshot")
        ax.set_ylabel("MW  (positiv = bus0→bus1)")
        ax.axhline(0, color="black", linewidth=0.5)
        plt.tight_layout()
        plt.savefig(output_dir / f"link_flows_{country}.png")
        plt.close()

    # -------------------------------------------------------------------------
    # 4. Investment-Ergebnisse
    # -------------------------------------------------------------------------
    invested = gens_country[gens_country.p_nom_extendable].copy()
    if not invested.empty:
        invested["p_nom_new"] = (
            n.generators.p_nom_opt[invested.index] - invested["p_nom"]
        ).clip(lower=0)
        
        inv_by_carrier = (
            invested.groupby(["bus", "carrier"])["p_nom_new"]
            .sum()
            .unstack("carrier", fill_value=0)
        )
        colors = [TECH_COLORS.get(c, "#696969") for c in inv_by_carrier.columns]
        
        fig, ax = plt.subplots(figsize=(10, 6))
        inv_by_carrier.plot.bar(ax=ax, stacked=True, color=colors, alpha=0.8)
        ax.set_title(f"Zubau je Bus und Carrier ({country})")
        ax.set_ylabel("MW")
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        plt.savefig(output_dir / f"investment_results_{country}.png", dpi=150)
        plt.close()

    # -------------------------------------------------------------------------
    # 5. CO₂ nach Carrier / Generator
    # -------------------------------------------------------------------------
    co2_per_gen = gens_country.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    co2_base = (
        n.generators_t.p[gens_country.index]
        .clip(lower=0)
        .div(gens_country.efficiency)
        .multiply(co2_per_gen)
    )

    co2_configs = [
        {
            "groupby":  gens_country.carrier,
            "title":    f"CO₂ nach Carrier ({country})",
            "filename": f"co2_by_carrier_{country}.png",
        },
        {
            "groupby":  gens_country.index,
            "title":    f"CO₂ nach Generator ({country})",
            "filename": f"co2_by_generator_{country}.png",
        },
    ]

    for cfg in co2_configs:
        emissions = (
            co2_base
            .T
            .groupby(cfg["groupby"])
            .sum()
            .T
            .sum()
        )
        
        # Colors: Carrier-basiert wenn nach Carrier, sonst nach Generator-Carrier
        if cfg["groupby"].name == "carrier":
            colors = [TECH_COLORS.get(c, "#696969") for c in emissions.index]
        else:
            colors = [TECH_COLORS.get(n.generators.loc[g, "carrier"], "#696969") 
                      for g in emissions.index]
        
        fig, ax = plt.subplots(figsize=(10, 5))
        emissions.plot.bar(ax=ax, color=colors, alpha=0.8)
        ax.set_title(f"{cfg['title']}  (Total: {emissions.sum():.0f} tCO₂)")
        ax.set_ylabel("tCO₂")
        ax.set_xlabel("")
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        plt.savefig(output_dir / cfg["filename"], dpi=150)
        plt.close()

    print(f"Plots gespeichert in: {output_dir}  (Land: {country})")




def main():
    print("Start")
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

    print("build model")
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


    # look at modelinspection.py to see how to inspect the model before solving

   

    print("optimize")
    status = n.optimize(**optimize_kwargs)
   
    # koimmt da grad 0 raus???

    
    output_dir = args.base / args.model_dir / args.year / "output"
    plot_results(n, output_dir, country="AT")   # ← Land wählbar
    plot_results(n, output_dir, country="DE")   # ← Land wählbar

    has_kvl = any("Kirchhoff-Voltage-Law" in str(name) for name in n.model.constraints)
    print("has KVL constraint:", has_kvl)

    print("opt status raw:", status)
    print("dispatch abs sum:", float(n.generators_t.p.fillna(0).abs().sum().sum()))
    print(
        "load shed sum:",
        float(n.generators_t.p.filter(like="_load_shed").fillna(0).sum().sum()),
    )

   

    print("model status:", getattr(n.model, "status", None))
    print("objective expression:", n.model.objective)

    print("\n=== Summary ===")
    print(f"Buses: {len(n.buses)}")
    print(f"Lines: {len(n.lines)}")
    print(f"Links: {len(n.links)}")
    print(f"Generators: {len(n.generators)}")
    print(f"Loads: {len(n.loads)}")
    print(f"Snapshots: {len(n.snapshots)}")
    print(f"Total load: {float(n.loads_t.p_set.fillna(0).sum().sum()):.2f}")

    print("\n=== Bus prices (first 5 snapshots) ===")
    print(n.buses_t.marginal_price.head())

    print("\n=== Generator dispatch (first 5 snapshots, first 10 generators) ===")
    print(n.generators_t.p.iloc[:5, :10])



    print(n.model.constraints)
    # RHS (rechte Seite = die Schranke) für Stunde 0
    c=n.model.constraints["Generator-fix-p-lower"]

    # RHS als DataFrame
    c.rhs.sel(snapshot=0).to_pandas()

    # LHS-Koeffizienten (die 1en) als xarray
    c.lhs.coeffs.sel(snapshot=0).to_pandas()

    #Oder einfach die Lösung nach solve - das ist übersichtlicher:
    # Dispatch Stunde 0, nur AT
    n.generators_t.p.iloc[0].filter(like="AT").sort_values(ascending=False)


    # Hast du nach dem Solve carrier gesetzt?
    print(n.generators.carrier.value_counts())

    # CO2 auswerten (nur wenn Carrier + efficiency gesetzt):
    co2_per_gen = n.generators.carrier.map(n.carriers.co2_emissions).fillna(0.0)
    emissions = (
        n.generators_t.p
        .clip(lower=0)                      # ← nur positive Dispatch
        .div(n.generators.efficiency)
        .multiply(co2_per_gen)
        .sum()
        .groupby(n.generators.carrier)      # ← nach Carrier aufschlüsseln
        .sum()
    )
    print(emissions)                                    # Aufschlüsselung nach Carrier
    print(f"Total CO2: {emissions.sum():.0f} tCO2")    # ← .sum() für Gesamtwert


if __name__ == "__main__":
    main()

