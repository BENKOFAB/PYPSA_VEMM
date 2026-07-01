

import re
import pandas as pd


def _label_to_var_asset(model, label):
    """Map a linopy variable label to (var_name, asset_name) as robustly as possible."""
    var_name = None
    asset = None

    try:
        var_name = model.variables.get_name_by_label(label)
    except Exception:
        var_name = None

    try:
        pos = model.variables.get_label_position([label])
        if len(pos):
            pos0 = pos[0]
            if isinstance(pos0, tuple) and len(pos0) >= 2:
                if var_name is None and isinstance(pos0[0], str):
                    var_name = pos0[0]
                coord = pos0[1]
                if isinstance(coord, dict):
                    asset = coord.get("name")
                elif isinstance(coord, (tuple, list)) and len(coord):
                    # For variables indexed by (snapshot, name), asset is typically last entry.
                    asset = coord[-1]
                else:
                    asset = coord
    except Exception:
        pass

    if var_name is None or asset is None:
        try:
            fmt = model.variables.format_labels([label])
            if isinstance(fmt, (list, tuple)) and len(fmt):
                fmt = fmt[0]
            if isinstance(fmt, str):
                m = re.search(r"([A-Za-z0-9_]+-[A-Za-z0-9_]+)\[([^\]]+)\]", fmt)
                if m:
                    if var_name is None:
                        var_name = m.group(1)
                    idx = m.group(2)
                    parts = [p.strip() for p in idx.split(",", 1)]
                    if asset is None:
                        asset = parts[1] if len(parts) > 1 else parts[0]
        except Exception:
            pass

    return var_name, asset


def _extract_nodal_terms(con, model, bus, snapshot):
    """Extract all terms for one nodal-balance row from structured coeff/var arrays."""
    coeff_da = con.coeffs.sel(name=bus, snapshot=snapshot)
    vars_da = con.vars.sel(name=bus, snapshot=snapshot)

    coeffs = coeff_da.values.reshape(-1)
    labels = vars_da.values.reshape(-1)

    rows = []
    for coef, raw_label in zip(coeffs, labels):
        if pd.isna(coef):
            continue

        coef = float(coef)
        if abs(coef) < 1e-14:
            continue

        if pd.isna(raw_label):
            continue

        try:
            label = int(raw_label)
        except Exception:
            continue

        if label < 0:
            continue

        var_name, asset = _label_to_var_asset(model, label)
        if var_name is None:
            continue

        comp, attr = (var_name.split("-", 1) + [""])[:2]
        rows.append(
            {
                "coef": coef,
                "component": comp,
                "attribute": attr,
                "asset": asset,
                "var": var_name,
                "label": label,
            }
        )

    return rows



def explain_nodal_balance(n, bus, snapshot):
    con = n.model.constraints["Bus-nodal_balance"]

    lhs_row = con.lhs.sel(name=bus, snapshot=snapshot)
    rhs_row = con.rhs.sel(name=bus, snapshot=snapshot)
    sign_row = con.sign.sel(name=bus, snapshot=snapshot)

    rows = _extract_nodal_terms(con, n.model, bus, snapshot)

    # Compatibility fallback for unusual backends where structured arrays are unavailable.
    if not rows:
        txt = str(lhs_row)
        if "..." in txt:
            print("Hinweis: LHS-Text ist gekürzt ('...').")
            print("Versuche Fallback-Parsing; Ergebnis kann unvollständig sein.")
            print()

        pat = re.compile(r'([+-])\s*([0-9.]+)\s*([A-Za-z0-9_]+-[A-Za-z0-9_]+)\[([^\]]+)\]')
        for m in pat.finditer(txt):
            sgn, coef, var, idx = m.groups()
            coef = float(coef) * (1 if sgn == "+" else -1)
            parts = [p.strip() for p in idx.split(",", 1)]
            asset = parts[1] if len(parts) > 1 else parts[0]
            comp = var.split("-", 1)[0]
            attr = var.split("-", 1)[1]
            rows.append(
                {
                    "coef": coef,
                    "component": comp,
                    "attribute": attr,
                    "asset": asset,
                    "var": var,
                    "label": None,
                }
            )

    df = pd.DataFrame(rows)

    if df.empty:
        print("Konnte keine Terme parsen. Zeige rohe Gleichung:")
        print(lhs_row)
        print(sign_row.item(), rhs_row.item())
        return None

    # Schönere Übersichten
    summary = (
        df.groupby(["component", "attribute"], as_index=False)
          .agg(n_terms=("var", "count"), coef_sum=("coef", "sum"))
          .sort_values(["component", "attribute"])
    )

    print(f"\nNodal balance @ bus={bus}, snapshot={snapshot}")
    print(f"Constraint: LHS {sign_row.item()} RHS")
    print(f"RHS value: {float(rhs_row.item())}\n")

    print("1) Welche Blöcke sind enthalten?")
    print(summary.to_string(index=False))

    print("\n2) Einzelterme (sortiert):")
    print(df.sort_values(["component", "asset"]).to_string(index=False))

    return {"terms": df, "summary": summary, "rhs": rhs_row.item(), "sign": sign_row.item()}


def evaluate_nodal_balance_numeric(n, bus, snapshot, print_terms=False):
    """Evaluate the nodal balance equation numerically for one bus and snapshot.

    Requires a solved model (run n.optimize() or n.optimize.solve_model() first).
    Returns term-level and block-level (component/attribute) MW contributions.
    """
    info = explain_nodal_balance(n, bus=bus, snapshot=snapshot)
    if info is None:
        return None

    terms = info["terms"].copy()
    con = n.model.constraints["Bus-nodal_balance"]
    rhs_val = float(con.rhs.sel(name=bus, snapshot=snapshot).item())

    def _lookup_solution(var_name, asset_name, snap):
        try:
            var_obj = n.model.variables[var_name]
        except Exception:
            return float("nan")

        data = getattr(var_obj, "solution", None)
        if data is None:
            return float("nan")

        try:
            indexers = {}
            if "snapshot" in data.dims:
                indexers["snapshot"] = snap
            if "name" in data.dims:
                indexers["name"] = asset_name

            selected = data.sel(indexers) if indexers else data
            return float(selected.item())
        except Exception:
            return float("nan")

    terms["solution_value"] = [
        _lookup_solution(v, a, snapshot) for v, a in zip(terms["var"], terms["asset"])
    ]
    terms["contribution_mw"] = terms["coef"] * terms["solution_value"]

    block = (
        terms.groupby(["component", "attribute"], as_index=False)
        .agg(
            n_terms=("var", "count"),
            contribution_mw=("contribution_mw", "sum"),
        )
        .sort_values(["component", "attribute"])
    )

    lhs_total = float(terms["contribution_mw"].sum())
    residual = lhs_total - rhs_val

    print(f"\nNumeric nodal balance @ bus={bus}, snapshot={snapshot}")
    print(f"LHS sum: {lhs_total:.6f} MW")
    print(f"RHS    : {rhs_val:.6f} MW")
    print(f"LHS-RHS: {residual:.6e} MW")

    print("\nBlock contributions (MW):")
    print(block.to_string(index=False))

    if print_terms:
        print("\nTerm contributions (MW):")
        print(
            terms[["coef", "var", "asset", "solution_value", "contribution_mw"]]
            .sort_values(["var", "asset"])
            .to_string(index=False)
        )

    return {
        "terms": terms,
        "block": block,
        "lhs_total_mw": lhs_total,
        "rhs_mw": rhs_val,
        "residual_mw": residual,
    }


#evaluate_nodal_balance_numeric(n, bus="AT", snapshot=n.snapshots[0])
#explain_nodal_balance(n, bus="AT", snapshot=n.snapshots[0])


