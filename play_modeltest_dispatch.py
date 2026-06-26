# %%

from pathlib import Path
import argparse
import logging
# %%


import pandas as pd
import pypsa

# %%

def read_param_table(input_dir: Path, filename: str, value_col: str):
    df = pd.read_csv(input_dir / filename, encoding="utf-8")
    return df[["OBJ_NAME", value_col]].rename(columns={value_col: "value"})


def build_network(input_dir: Path, year: str, snapshots: int) -> pypsa.Network:
    # Core tables
    plants_at_node = read_param_table(input_dir, "p_plants_at_node.csv", year)
    plants_capacity = read_param_table(
        input_dir, "p_plants_generation_capacity.csv", year
    )
    plants_vom = read_param_table(input_dir, "p_plants_vom_generation.csv", year)
    plants_cost_scalar = read_param_table(input_dir, "p_plants_cost_scalar.csv", year)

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

    n = pypsa.Network()
    n.set_snapshots(pd.RangeIndex(n_snapshots, name="snapshot"))

    # Merge plant metadata.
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
    plants["p_nom"] = pd.to_numeric(plants["p_nom"], errors="coerce").fillna(0.0)
    plants["vom"] = pd.to_numeric(plants["vom"], errors="coerce").fillna(0.0)
    plants["cost_scalar"] = pd.to_numeric(
        plants["cost_scalar"], errors="coerce"
    ).fillna(1.0)

    # VOM values are often stored scaled (e.g. 2500 -> 25 EUR/MWh).
    # Keep this explicit so the toy dispatch remains interpretable.
    plants["marginal_cost"] = plants["vom"] * plants["cost_scalar"] / 100.0

    line_buses = set(lines_from["value"].dropna().astype(str)).union(
        set(lines_to["value"].dropna().astype(str))
    )
    buses = sorted(
        set(plants["bus"].dropna().astype(str))
        .union(set(demand_profile_names["OBJ_NAME"].dropna().astype(str)))
        .union(line_buses)
    )

    for bus in buses:
        n.add("Bus", bus)

    # Add lines.
    lines = lines_from.rename(columns={"value": "bus0"}).merge(
        lines_to.rename(columns={"value": "bus1"}), on="OBJ_NAME", how="inner"
    )
    lines = lines.merge(
        lines_cap.rename(columns={"value": "s_nom"}), on="OBJ_NAME", how="left"
    )
    lines["s_nom"] = pd.to_numeric(lines["s_nom"], errors="coerce").fillna(0.0)

    for _, row in lines.iterrows():
        n.add(
            "Line",
            row["OBJ_NAME"],
            bus0=str(row["bus0"]),
            bus1=str(row["bus1"]),
            s_nom=float(row["s_nom"]),
            x=0.1,
            r=0.01,
        )

    # Add generators and availability time series.
    avail_map = dict(zip(avail_profile_names["OBJ_NAME"], avail_profile_names["value"]))
    for _, row in plants.iterrows():
        plant = str(row["OBJ_NAME"])
        bus = str(row["bus"])
        p_nom = float(row["p_nom"])

        if p_nom <= 0:
            continue

        n.add(
            "Generator",
            plant,
            bus=bus,
            p_nom=p_nom,
            marginal_cost=float(row["marginal_cost"]),
        )

        profile_col = avail_map.get(plant)
        if profile_col in avail_profiles.columns:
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
        )

    # Add loads with time series.
    demand_map = dict(
        zip(demand_profile_names["OBJ_NAME"], demand_profile_names["value"])
    )
    for bus in buses:
        n.add("Load", f"{bus}_load", bus=bus, p_set=0.0)
        profile_col = demand_map.get(bus)
        if profile_col in demand_profiles.columns:
            n.loads_t.p_set.loc[:, f"{bus}_load"] = (
                pd.to_numeric(
                    demand_profiles[profile_col].iloc[:n_snapshots], errors="coerce"
                )
                .fillna(0.0)
                .to_numpy()
            )

    return n

# %%

def main():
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

    status = n.optimize(**optimize_kwargs)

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
        c = n.model.constraints["Generator-fix-p-lower"]

        # RHS als DataFrame
        c.rhs.sel(snapshot=0).to_pandas()

        # LHS-Koeffizienten (die 1en) als xarray
        c.lhs.coeffs.sel(snapshot=0).to_pandas()

        # Oder einfach die Lösung nach solve - das ist übersichtlicher:
        # Dispatch Stunde 0, nur AT
        n.generators_t.p.iloc[0].filter(like="AT").sort_values(ascending=False)



if __name__ == "__main__":
    main()

