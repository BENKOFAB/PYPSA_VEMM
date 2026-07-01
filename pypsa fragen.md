https://docs.pypsa.org/latest/user-guide/design/#network-components

https://docs.pypsa.org/latest/user-guide/design/


Load	loads	Loads represent a demand at the bus they are connected to (e.g. PQ power consumer).

-> is die last nur elektrisch oder kann sie auch thermisch sein?

ANTWORT:  Load: Elektrisch oder thermisch?
Beides möglich – Load ist generisch. Was zählt ist der carrier des Bus, an dem die Last hängt:





Carrier vs Transformer was is was genau !

antwort:  Transformer
Echtes Bauteil – verbindet zwei AC-Busse gleichen Carriers aber unterschiedlicher Spannungsebene.

fürs marktmodel: Transformer ✗ → nicht nötig (keine Spannungsebenen)


n.components.generators.static.carrier 
-> sollte man die befüllen oder is es egal (hmm nachedem alles strom ist,ists wahrscheinlich egal)
https://docs.pypsa.org/latest/api/components/types/generators/#pypsa.components.Generators.add
(bzw siehe auch modelinspection.py)


 # Was ist ein Carrier?
    # Ein Carrier ist ein Metadaten-Label das zwei verschiedene Dinge beschreibt,
    # je nachdem ob er an einem Generator oder an einem Bus hängt:
    #
    # Carrier am GENERATOR = Energieträger / Brennstoff (womit wird erzeugt?)
    #   → z.B. gas, coal, lignite, oil, nuclear, biomass
    #   → Hauptzweck: CO2-Tracking (co2_emissions tCO2/MWh_th)
    #   → Nebenzzweck: Statistiken & Aggregation nach Technologie
    #
    # Carrier am BUS = Energieform / Medium (was fließt durch das Netz?)
    #   → z.B. AC, DC, heat, hydrogen, gas
    #   → Hauptzweck: definiert den Sektor / welche Komponenten verbunden werden dürfen
    #   → Relevant erst bei Sektorkopplung (Strom + Wärme + H2 + Gas)
    #   → Beispiele:
    #       n.add("Bus", "AT_el",   carrier="AC")       # Stromnetz
    #       n.add("Bus", "AT_heat", carrier="heat")     # Wärmenetz
    #       n.add("Bus", "AT_h2",   carrier="hydrogen") # Wasserstoffnetz
    #
    # Für dieses Modell (reines Strommarktmodell, 1 Node/Land):
    #   → Generator-Carrier: werden gesetzt (CO2-Tracking)
    #   → Bus-Carrier:       nicht explizit gesetzt (nur AC, kein Multi-Sektor)
    # -------------------------------------------------------------------------







n.investment_periods muss ich das auf 1 ich mag ja das er investierne kann . 
-> definieren der investkanditaten !!!


https://docs.pypsa.org/latest/user-guide/design/#data-storage
1. n.generators_t
n.components.generators.dynamic
zeigen dasselbe 
aber wo is n.generators_t implementiert

2. Separation of Inputs and Outputs¶
Input and output data is strictly separated, such that inputs are not overwritten by outputs. For instance, set points (p_set) are stored separately from actual dispatch points (p).

woran erkenn ich was nun input was output ist,bsp  
n.components.generators.static
n.components.generators.annuity ,.....
scheint ja alles input !


2. antwort 


n.components.generators.defaults[["status", "type","default"]]

#which are series and which are not 
isseries=n.components.generators.defaults["type"].str.contains("series", case=False, na=False)

n.components.generators.defaults[~isseries]
n.components.generators.defaults[isseries]

static values live in n.generators or n.components.generators.static 
time-varying values live in n.generators_t or n.components.generators.dynamic



defaults is metadata (attribute definitions: status, type, default, etc.).
static and dynamic are actual values.
So for input/output classification, defaults is the right place. For real model data, use generators / generators_t (or static / dynamic through Components API).




#

When to use Link instead?

Use the Link component if you have the fuel of the generator represented by a Bus and you want to model the conversion of that fuel to electricity, e.g. a gas-fired power plant with a gas bus.

- vl spannend wenn wir gasbilanzgleichungen machen (oder wie könnte man das modellieren?)
n.buses.carrier
name
AT    AC
DE    AC
-> müsste man noch gas carier machen dafür? 


https://docs.pypsa.org/latest/user-guide/components/generators/


https://docs.pypsa.org/latest/user-guide/components/links/ 
(bzw auch https://docs.pypsa.org/latest/user-guide/components/processes/


https://docs.pypsa.org/latest/user-guide/optimization/energy-balance/

wo sehe ich im modell die gleichung der energy balance ?




https://docs.pypsa.org/latest/user-guide/network-optimization/#modify-model-re-optimize
With the access to the model instance we gain a lot of flexibility. Let's say, for example, we want to remove the Kirchhoff Voltage Law constraint, thus converting the model to a transport model. This can be done via


Routine:
define_nodal_balance_constraints()

Modul:
pypsa.optimization.constraints

inspizieren:
1.Modell bauen (ohne Solve reicht zum Anschauen):
m = n.optimize.create_model()

2.Nodal-Balance-Constraint finden:
[name for name in n.model.constraints if "nodal_balance" in name]
oder [name for name in n.model.constraints] um alle glg zu sehen 

3.Gleichung inspizieren: eg 

3a
con = n.model.constraints["Bus-nodal_balance"]
con.lhs
con.sign
con.rhs

bus = "AT"
t = n.snapshots[0]   # oder z.B. 0, falls deine Snapshots int sind

lhs_at = con.lhs.sel(name=bus, snapshot=t)
rhs_at = con.rhs.sel(name=bus, snapshot=t)
sgn_at = con.sign.sel(name=bus, snapshot=t)
print(lhs_at)

3b n.optimize.create_model()
n.model.to_file("model.lp")
-des eher unleserlich für mich 






>>> n.model.constraints.remove("Kirchhoff-Voltage-Law")

-muss ich also die NTC lines als links definieren 
oder kann ich die auch als line definieren und dann die constraint entfernen, sodass es quasi eine transport line ist ?

(vergleich vl https://docs.pypsa.org/latest/examples/simple-electricity-market-examples/#single-bidding-zone-with-fixed-load-several-periods)


line: AC-Leitung mit Impedanz/Reaktanz braucht R, X, Leitungsparameter (komplett sinnlos bei NTC !)
link :Freier Fluss, nur durch Kapazität begrenzt

da wir ntc haben -> LINK!
