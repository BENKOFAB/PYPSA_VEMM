from __future__ import annotations

import inspect
from typing import Any


def _resolve_component_accessor(n: Any, component: str):
    """Return a PyPSA component accessor from names like 'generators' or 'Generator'."""
    c_name = component.strip()

    # Preferred: plural/list-name style, e.g. n.components.generators
    if hasattr(n.components, c_name):
        return getattr(n.components, c_name)

    # Fallback: component-name style, e.g. n.components['Generator']
    if c_name in n.components:
        return n.components[c_name]

    # Try common capitalization conversion.
    alt = c_name[0].upper() + c_name[1:] if c_name else c_name
    if alt in n.components:
        return n.components[alt]

    raise KeyError(f"Unknown component '{component}'. Try e.g. 'generators' or 'Generator'.")


def _safe_head_index(idx, n: int):
    try:
        return list(idx[:n])
    except Exception:
        return list(idx)[:n]


def trace_parameter(
    n: Any,
    component: str = "generators",
    parameter: str = "p_nom_extendable",
    max_rows: int = 12,
    create_model: bool = False,
) -> None:
    """Trace how a component parameter is represented and used in PyPSA.

    Parameters
    ----------
    n : pypsa.Network
        Network object.
    component : str
        Component name, e.g. 'generators', 'links', 'storage_units', 'Generator'.
    parameter : str
        Column in component.static to inspect, e.g. 'p_nom_extendable'.
    max_rows : int
        Max rows shown in previews.
    create_model : bool
        If True, calls n.optimize.create_model() and prints matching variables/constraints.
    """
    c = _resolve_component_accessor(n, component)

    print("\n=== Component Basics ===")
    print(f"component class: {type(c).__name__}")
    print(f"component name:  {getattr(c, 'name', '<unknown>')}")
    print(f"rows in static:  {len(c.static)}")

    print("\n=== Operational Attribute Map ===")
    op = getattr(c, "_operational_attrs", {})
    print(op)

    print("\n=== Static Columns Check ===")
    print(f"parameter requested: {parameter}")
    print(f"exists in static columns: {parameter in c.static.columns}")
    if parameter not in c.static.columns:
        cols = list(c.static.columns)
        preview = cols[: max_rows * 2]
        print("available columns (preview):")
        print(preview)
        return

    print("\n=== Parameter Preview ===")
    preview_cols = [parameter]
    for extra in ("p_nom", "p_nom_min", "p_nom_max", "p_nom_opt"):
        if extra in c.static.columns and extra not in preview_cols:
            preview_cols.append(extra)
    print(c.static[preview_cols].head(max_rows))

    print("\n=== Key Index Sets ===")
    for prop in ("extendables", "fixed", "committables"):
        if hasattr(c, prop):
            values = getattr(c, prop)
            print(f"{prop}: {len(values)} (first {max_rows})")
            print(_safe_head_index(values, max_rows))

    print("\n=== Which Flag Controls Extendability ===")
    nom_ext = op.get("nom_extendable") if isinstance(op, dict) else None
    print(f"nom_extendable mapping: {nom_ext}")
    if nom_ext and nom_ext in c.static.columns:
        selected = c.static.loc[c.static[nom_ext]].head(max_rows)
        subset_cols = [col for col in (nom_ext, "p_nom", "p_nom_min", "p_nom_max") if col in selected.columns]
        if subset_cols:
            print(f"rows where {nom_ext} == True (preview):")
            print(selected[subset_cols])

    print("\n=== Source: extendables property ===")
    try:
        # type(c).extendables is a property; fget is the implementation.
        src = inspect.getsource(type(c).extendables.fget)
        print(src)
    except Exception as exc:
        print(f"Could not read extendables source: {exc}")

    print("\n=== Optimization Function Hooks ===")
    try:
        import pypsa.optimization.constraints as cons

        print("define_nominal_constraints_for_extendables:")
        print(inspect.getsource(cons.define_nominal_constraints_for_extendables))

        print("define_operational_constraints_for_extendables:")
        print(inspect.getsource(cons.define_operational_constraints_for_extendables))
    except Exception as exc:
        print(f"Could not inspect optimization constraint functions: {exc}")

    if not create_model:
        print("\n=== Model Introspection Skipped ===")
        print("Pass create_model=True to inspect generated model variables/constraints.")
        return

    print("\n=== Build Model and Inspect Generated Artifacts ===")
    try:
        m = n.optimize.create_model()
    except Exception as exc:
        print(f"Could not create model: {exc}")
        return

    comp_name = getattr(c, "name", "")
    param_l = parameter.lower()
    name_l = str(comp_name).lower()

    var_matches = [k for k in m.variables if (name_l in k.lower()) and (param_l.split("_")[0] in k.lower())]
    con_matches = [k for k in m.constraints if (name_l in k.lower()) and (param_l.split("_")[0] in k.lower())]

    print("matching variables:")
    print(var_matches[: max_rows * 4])

    print("matching constraints:")
    print(con_matches[: max_rows * 8])


if __name__ == "__main__":
    print("This module is intended for interactive use with an existing pypsa.Network object.")
    print("Example:")
    print("  from automodelinspect import trace_parameter")
    print("  trace_parameter(n, component='generators', parameter='p_nom_extendable', create_model=True)")
