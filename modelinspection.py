#run play_modeldispatch 
# till     print("optimize")
#    status = n.optimize(**optimize_kwargs)
# also bis zum aufbau des models !



#https://docs.pypsa.org/latest/user-guide/design/



import pypsa


print(n)
print("snapshots:", len(n.snapshots))
print("buses:", len(n.buses))
print("lines:", len(n.lines))
print("generators:", len(n.generators))
print("loads:", len(n.loads))

n.generators[["bus", "p_nom", "marginal_cost"]].head(20)
n.loads[["bus"]].head(20)

#Check the time series that drive the optimization:
n.generators_t.p_max_pu.head()
n.loads_t.p_set.head()


print("total load:")
print(n.loads_t.p_set.sum())

#Useful sanity checks before solving:
print("total available generation capacity by unit:")
print((n.generators["p_nom"]).head())

print("effective max generation in first snapshot:")
print((n.generators["p_nom"] * n.generators_t.p_max_pu.iloc[0]).sort_values(ascending=False).head(20))


# how to inspect apckage pypsa 

#example:  n.generators.head() has column  p_nom_extendable what is it doing 

# look in online documenattion 
#https://docs.pypsa.org/latest/api/components/types/generators/#pypsa.components.Generators.add
#https://docs.pypsa.org/latest/user-guide/optimization/capacity-limits/


# look in code itself 
#...pypsa\components\components.py


# components\components.py
#def extendables(self) 
#... 
#    extendable_col = self._operational_attrs["nom_extendable"]
'''
so column p_nom_extendable is used to indicate whether the 
nominal capacity of a generator can be extended
(i.e., increased) during the optimization process.
If p_nom_extendable is set to True for a generator,
 it means that the 
optimization model can choose to invest in 
additional capacity for that generator,
 subject to any constraints defined in the model.
This allows for more flexible planning and
 investment decisions in the energy system being modeled.
'''

#optimization\constraints.py 
define_operational_constraints_for_extendables
define_nominal_constraints_for_extendables



n.components
'''
PyPSA Components Store
======================
- 2 'Bus' Components
- 1 'Carrier' Components
- 40 'Generator' Components
- 2 'Load' Components
- 2 'Link' Components
- 0 'Store' Components
- 0 'StorageUnit' Components
- 0 'Line' Components


# siehe component.py da sind beispiele auch drin in jeder property
# z.B. n.components.generators.description

 #n.components.generators.units

 n.components.generators.dynamic # dynamische generator daten (eg profile)
 n.components.generators.static # statische generator  daten (eg p_nom, marginal_cost,..)

n.generators_t


n.components.generators.description
n.components.generators.annuity
n.components.generators.overnight_cost 
        'Power generator for the bus carrier it attaches to.'



https://docs.pypsa.org/latest/api/components/components/#pypsa.Components



'''  


