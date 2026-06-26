
#https://docs.pypsa.org/latest/examples/simple-electricity-market-examples/


# %%
import numpy as np

import pypsa


# %%

# marginal costs in EUR/MWh
marginal_costs = {"Wind": 0, "Hydro": 0, "Coal": 30, "Gas": 60, "Oil": 80}

# power plant capacities (nominal powers in MW) in each country (not necessarily realistic)
power_plant_p_nom = {
    "South Africa": {"Coal": 35000, "Wind": 3000, "Gas": 8000, "Oil": 2000},
    "Mozambique": {
        "Hydro": 1200,
    },
    "Eswatini": {
        "Hydro": 600,
    },
}




# transmission capacities in MW (not necessarily realistic)
transmission = {
    "South Africa": {"Mozambique": 500, "Eswatini": 250, "Namibia": 600, "Botswana": 800},
    "Mozambique": {"Eswatini": 100},
}

# country electrical loads in MW (not necessarily realistic)
loads = {
    "South Africa": 42000,
    "Mozambique": 650,
    "Eswatini": 250,
    "Namibia": 500,
    "Botswana": 700,
}

n = pypsa.Network()

# Add one bus per country in the loads table.
for country in loads:
    n.add("Bus", country)
# %%



n
loads

# %%



for country, techs in power_plant_p_nom.items():
    for tech, p_nom in techs.items():
        n.add(
            "Generator",
            f"{country} {tech}",
            bus=country,
            p_nom=p_nom,
            marginal_cost=marginal_costs[tech],
        )

for country, p_set in loads.items():
    n.add("Load", f"{country} load", bus=country, p_set=p_set)

for country0, neighbours in transmission.items():
    for country1, p_nom in neighbours.items():
        n.add("Line", f"{country0}-{country1}", bus0=country0, bus1=country1, x=0.1, r=0.01, s_nom=p_nom)

n.sanitize()
n.optimize(include_objective_constant=False)

# %%

n.loads_t.p

n.generators_t.p

n.buses_t.marginal_price
# %%
