

# Das Minimum was du brauchst:

# ✅ Datentypen
numbers = 42
text = "Hello"
liste = [1, 2, 3]
dictionary = {"coal": 30, "gas": 60}  # ← Wichtig für PyPSA!

# ✅ Loops
for generator in ["coal", "gas", "wind"]:
    print(f"Adding {generator}")

# ✅ Funktionen
def calculate_cost(price, quantity):
    return price * quantity

# ✅ List Comprehensions (super nützlich!)
prices = [30, 60, 0]  # coal, gas, wind
doubled = [p * 2 for p in prices]
print("prices:", prices)
print("doubled:", doubled)



quantities = [100, 160, 20]





import pandas as pd

# Wie in R: data.frame()
generators = pd.DataFrame({
    'name': ['coal', 'gas', 'wind'],
    'capacity': [100, 50, 80],
    'cost': [30, 60, 0]
})

generators.head()       # Erste Zeilen
generators.info()       # Überblick
generators.describe()   # Statistiken
generators.shape        # (3, 3) = Zeilen, Spalten
generators.columns      # Spaltennamen