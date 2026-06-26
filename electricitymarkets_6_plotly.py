# Kopie von Beispiel 6 mit Plotly-Ausgabe
import numpy as np
import plotly.graph_objects as go
import pypsa
# %% Ohne copy - manchmal nur eine "View"!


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


# Plot Generatorleistung
fig_gen = go.Figure()
for gen in n.generators.index:
    fig_gen.add_trace(go.Scatter(
        x=n.snapshots,
        y=n.generators_t.p[gen],
        mode="lines+markers",
        name=gen
    ))
fig_gen.update_layout(
    title="Erzeugung der Generatoren (MW)",
    xaxis_title="Zeitschritt",
    yaxis_title="Leistung (MW)"
)
fig_gen.show()

# Plot Speicherfüllstand
fig_storage = go.Figure()
for storage in n.storage_units.index:
    fig_storage.add_trace(go.Scatter(
        x=n.snapshots,
        y=n.storage_units_t.state_of_charge[storage],
        mode="lines+markers",
        name=storage
    ))
fig_storage.update_layout(
    title="Speicherfüllstand (MWh)",
    xaxis_title="Zeitschritt",
    yaxis_title="Energie (MWh)"
)
fig_storage.show()

# Plot Grenzpreise
fig_price = go.Figure()
for bus in n.buses.index:
    fig_price.add_trace(go.Scatter(
        x=n.snapshots,
        y=n.buses_t.marginal_price[bus],
        mode="lines+markers",
        name=bus
    ))
fig_price.update_layout(
    title="Grenzpreis (EUR/MWh)",
    xaxis_title="Zeitschritt",
    yaxis_title="Preis (EUR/MWh)"
)
fig_price.show()

# %%
