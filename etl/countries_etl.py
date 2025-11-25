import re
import requests
import pandas as pd
from io import StringIO
from babel import Locale
from babel.core import UnknownLocaleError

URL = "https://www.iban.com/country-codes"

# -------- EXTRACT --------
html = requests.get(URL, timeout=30).text
# La tabla en IBAN es simple; read_html devuelve una lista de DataFrames
tables = pd.read_html(html, flavor="bs4", thousands=None, header=0)
df = None
for t in tables:
    # Buscamos la tabla que tenga estas columnas
    cols = [c.strip().lower() for c in t.columns.astype(str)]
    if {"country", "alpha-2 code", "alpha-3 code"}.issubset(set(cols)):
        df = t.copy()
        break
if df is None:
    raise RuntimeError("No se encontró la tabla esperada en la página de IBAN")

# -------- TRANSFORM --------
# Normalizamos nombres de columnas
df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
# Renombramos a nombres internos
df = df.rename(columns={
    "country": "name_en",
    "alpha-2_code": "alpha2",
    "alpha-3_code": "alpha3",
    "numeric": "numeric_code",
})

# Limpiezas
def clean_text(x):
    x = str(x).strip()
    x = re.sub(r"\s+", " ", x)
    return x

df["name_en"] = df["name_en"].map(clean_text)
df["flag_url"] = "/" + df["alpha2"].str.lower() + ".png"
df["alpha2"] = df["alpha2"].str.upper().str.strip()
df["alpha3"] = df["alpha3"].str.upper().str.strip()

# Mapeo a español usando CLDR vía Babel (territories por código alpha-2)
# Nota: CLDR usa códigos ISO-3166; algunos territorios especiales podrían no tener traducción.
loc_es = Locale.parse("es")
def to_spanish(alpha2, fallback_en):
    # Babel espera códigos tipo 'US', 'MX', etc.
    try:
        name = loc_es.territories.get(alpha2)
        if name and name.strip():
            return name
    except UnknownLocaleError:
        pass
    # Si no hay traducción, devolvemos el inglés como respaldo
    return fallback_en

df["name_es"] = df.apply(lambda r: to_spanish(r["alpha2"], r["name_en"]), axis=1)

# Ajustes finos de algunos nombres comunes (opcional)
custom_overrides = {
    "BO": "Bolivia",
    "CI": "Costa de Marfil",
    "CD": "Congo (Rep. Dem.)",
    "CG": "Congo",
    "CZ": "Chequia",
    "KR": "Corea del Sur",
    "KP": "Corea del Norte",
    "MK": "Macedonia del Norte",
    "PS": "Palestina, Estado de",
    "SY": "Siria",
    "TZ": "Tanzania",
    "VE": "Venezuela",
}
df["name_es"] = df.apply(
    lambda r: custom_overrides.get(r["alpha2"], r["name_es"]),
    axis=1
)

# Validaciones básicas
assert df["alpha2"].str.match(r"^[A-Z]{2}$").all()
assert df["alpha3"].str.match(r"^[A-Z]{3}$").all()
#assert df["flag_url"].notna().all()

# -------- LOAD --------
# Generamos un CSV temporal con el set final
out = df[["name_en", "name_es", "alpha2", "alpha3", "flag_url"]]
out.to_csv("country_seed.csv", index=False)
print("country_seed.csv generado con", len(out), "filas")
