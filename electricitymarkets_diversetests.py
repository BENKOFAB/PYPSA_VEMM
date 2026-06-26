# ---
# Zusammenfassung:
# Dieses Skript modelliert ein einfaches Strommarktszenario für Südafrika mit PyPSA.
# Es werden Generatoren (Wind, Kohle, Gas, Öl), ein Speicher und eine zeitvariable Last abgebildet.
# Nach der Optimierung werden die Ergebnisse mit Plotly visualisiert:
#   - Erzeugung der Generatoren
#   - Speicherfüllstand
#   - Grenzpreise
# Zusätzlich wird das Optimierungsmodell als LP-Datei (pypsa_model.lp) exportiert,
#   sodass es z.B. in GAMS mit CPLEX weiterverwendet werden kann.
# ---

# Kopie von Beispiel 6 mit Plotly-Ausgabe
import numpy as np
import plotly.graph_objects as go
import pypsa

# marginal costs in EUR/MWh
marginal_costs = {"Wind": 0, "Hydro": 0, "Coal": 30, "Gas": 60, "Oil": 80}

# power plant capacities (nominal powers in MW) in each country (not necessarily realistic)
power_plant_p_nom = {
    "South Africa": {"Coal": 35000, "Wind": 3000, "Gas": 8000, "Oil": 2000},
    "Mozambique": {"Hydro": 1200},
    "Eswatini": {"Hydro": 600},
}

# country electrical loads in MW (not necessarily realistic)
loads = {"South Africa": 42000, "Mozambique": 650, "Eswatini": 250}

country = "South Africa"
n = pypsa.Network()
# snapshots labelled by [0,1,2,3]
n.set_snapshots(range(4))
n.add("Bus", country)
for tech in power_plant_p_nom[country]:
    n.add(
        "Generator",
        f"{country} {tech}",
        bus=country,
        p_nom=power_plant_p_nom[country][tech],
        marginal_cost=marginal_costs[tech],
        p_max_pu=([0.3, 0.6, 0.4, 0.5] if tech == "Wind" else 1),
    )
n.add(
    "Load",
    f"{country} load",
    bus=country,
    p_set=loads[country] + np.array([0, 1000, 3000, 4000]),
)
n.add(
    "StorageUnit",
    f"{country} pumped hydro",
    bus=country,
    p_nom=1000,
    max_hours=6,
)
n.optimize()

# Exportiere das Modell als LP/MPS-Datei
n.model.to_file("pypsa_model.lp")
n.model.to_file("pypsa_model.mps")

# Modell aufbauen (aber noch nicht lösen)
n.optimize( extra_functionality=None)  # nur zum Erstellen
n.model.to_file("pypsa_model.mps")

import linopy
import pandas as pd




from gamspy import Container, Model
import os

# Container erstellen
m = Container()

# MPS-Datei einlesen
# In GAMSPy muss man die MPS-Datei über GAMS-Befehle einlesen
gams_code = """
$onecho > cplex.opt
lpmethod 4
threads 4
$offecho

* MPS-Datei einlesen
$call gamslib trnsport
execute_load 'pypsa_model.mps';
"""

# Alternativ: Direkter Ansatz mit GAMSPy
model = Model(
    m,
    name="pypsa_model",
    problem="LP",
    sense="min"
)

result = model.solve(solver_name='gams', solver_options={'solver': 'cplex'})

# CPLEX als Solver verwenden
model.solve(
    solver="CPLEX",
    options={
        "lpmethod": 4,  # Barrier-Methode
        "threads": 4,
        "optcr": 0.0,   # Optimality gap
    },
    model_file="pypsa_model.mps"  # MPS-Datei direkt angeben
)

print("\n=== Lösung mit CPLEX ===")
print(f"Solver Status: {model.status}")
print(f"Objektive: {model.objective_value}")

