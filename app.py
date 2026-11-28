"""
app.py - Interfaz web para graficar ensayos GDS: varias gráficas simultáneas,
ajustes por columna y configuración reutilizable entre archivos.

Ejecutar localmente:  streamlit run app.py
"""
import copy
import io
import json
import re

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from gds_core import ESCALAS, ajustes_union, graficar, leer_gds, opciones_ejes, resumen

st.set_page_config(page_title="Visualizador GDS", layout="wide")
st.title("Visualizador de ensayos GDS")

# Widgets que forman la configuración guardable (se conservan al cambiar de archivo).
CLAVES_CONFIG = [
    "x", "y", "intercambiar", "escala_x", "escala_y", "invertir_y",
    "modo", "desplazamiento", "stages", "mediana", "eje_union",
]


def _png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    return buf.getvalue()


def _nombre_archivo(titulo):
    base = re.sub(r"[^\w\- ]+", "", titulo).strip().replace(" ", "_")
    return f"{base or 'grafico'}.png"


def _fijar(clave, opciones, defecto):
    """Conserva el valor actual si es válido para el archivo cargado; si no, usa el defecto."""
    if st.session_state.get(clave) not in opciones:
        st.session_state[clave] = defecto if defecto in opciones else opciones[0]


def _aplicar_ajustes_columna(ensayo, ajustes_col):
    """Devuelve una copia del ensayo con los ajustes por columna ya sumados a los datos."""
    if not ajustes_col:
        return ensayo
    df = ensayo.df.copy()
    for a in ajustes_col:
        columna = a["columna"]
        if columna not in df.columns:
            continue
        mascara = df["stage"].isin(a["stages"])
        df.loc[mascara, columna] = df.loc[mascara, columna] + a["valor"]
    ensayo_ajustado = copy.copy(ensayo)
    ensayo_ajustado.df = df
    return ensayo_ajustado


def _seleccionar_todas_aj(stages_disponibles):
    st.session_state["aj_stages"] = list(stages_disponibles)


def _agregar_ajuste_columna():
    stages_sel = st.session_state.get("aj_stages", [])
    columna = st.session_state.get("aj_col")
    valor = float(st.session_state.get("aj_valor", 0.0))
    if not stages_sel or columna is None or valor == 0:
        return
    lista = list(st.session_state.get("ajustes_columna", []))
    lista.append({"stages": [int(s) for s in stages_sel], "columna": columna, "valor": valor})
    st.session_state["ajustes_columna"] = lista


def _quitar_ajuste_columna(indice):
    st.session_state["ajustes_columna"].pop(indice)


def _limpiar_ajustes_columna():
    st.session_state["ajustes_columna"] = []


def _eliminar(indice):
    st.session_state["graficas"].pop(indice)


def _cargar_config():
    """Se ejecuta al subir un .json de configuración, antes de redibujar los widgets."""
    archivo_cfg = st.session_state.get("cfg_up")
    if archivo_cfg is None:
        return
    try:
        cfg = json.loads(archivo_cfg.getvalue().decode("utf-8"))
        for clave in CLAVES_CONFIG:
            if clave in cfg:
                st.session_state[clave] = cfg[clave]
        if "ajustes" in cfg:
            st.session_state["ajustes_guardados"] = {
                int(k): tuple(v) for k, v in cfg["ajustes"].items()
            }
            st.session_state["version_ajuste"] = st.session_state.get("version_ajuste", 0) + 1
        if "ajustes_columna" in cfg:
            # Valida la estructura antes de guardarla
            st.session_state["ajustes_columna"] = [
                {"stages": [int(s) for s in a["stages"]],
                 "columna": str(a["columna"]),
                 "valor": float(a["valor"])}
                for a in cfg["ajustes_columna"]
            ]
        st.session_state["aviso_cfg"] = ("ok", f"Configuración cargada: {archivo_cfg.name}")
    except (ValueError, TypeError, AttributeError, KeyError, UnicodeDecodeError):
        st.session_state["aviso_cfg"] = ("error", "El archivo de configuración no es válido.")


if "graficas" not in st.session_state:
    st.session_state["graficas"] = []
graficas = st.session_state["graficas"]
st.session_state.setdefault("ajustes_columna", [])

archivo = st.sidebar.file_uploader("Archivo .gds", type=["gds", "csv"])

st.sidebar.subheader("Configuración")
st.sidebar.file_uploader(
    "Cargar configuración (.json)", type=["json"], key="cfg_up", on_change=_cargar_config
)
if "aviso_cfg" in st.session_state:
    tipo, mensaje = st.session_state.pop("aviso_cfg")
    if tipo == "ok":
        st.sidebar.success(mensaje)
    else:
        st.sidebar.error(mensaje)

if archivo is None:
    st.info("Sube un archivo .gds para empezar.")
    st.stop()

try:
    ensayo = leer_gds(archivo.getvalue(), nombre=archivo.name.rsplit(".", 1)[0])
except ValueError as err:
    st.error(f"No se pudo leer el archivo: {err}")
    st.stop()

# Los ajustes por columna se aplican a los datos antes de graficar y de mostrarlos
ensayo = _aplicar_ajustes_columna(ensayo, st.session_state["ajustes_columna"])

ejes = opciones_ejes(ensayo)
claves = list(ejes)
escalas = list(ESCALAS)
columnas_num = [c for c in ensayo.df.select_dtypes("number").columns if c != "stage"]

st.sidebar.subheader("Ejes")
_fijar("x", claves, "t")
x = st.sidebar.selectbox("Eje X", claves, key="x", format_func=lambda k: ejes[k])
_fijar("y", claves, "desp_axial")
y = st.sidebar.selectbox("Eje Y", claves, key="y", format_func=lambda k: ejes[k])
st.session_state.setdefault("intercambiar", False)
intercambiar = st.sidebar.checkbox("Intercambiar X e Y", key="intercambiar")
_fijar("escala_x", escalas, escalas[0])
escala_x = st.sidebar.radio("Escala X", escalas, key="escala_x", horizontal=True)
_fijar("escala_y", escalas, escalas[0])
escala_y = st.sidebar.radio("Escala Y", escalas, key="escala_y", horizontal=True)
st.session_state.setdefault("invertir_y", False)
invertir_y = st.sidebar.checkbox(
    "Invertir eje Y (valores hacia abajo)",
    key="invertir_y",
    help="Útil para perfiles de profundidad: el origen queda arriba.",
)

# Eje mostrado en X e Y (después del intercambio)
xc, yc = (y, x) if intercambiar else (x, y)

st.sidebar.subheader("Zoom")
limites = {}
if st.sidebar.checkbox("Límites manuales", key="lim_on"):
    c1, c2 = st.sidebar.columns(2)
    limites["xmin"] = c1.number_input("X mín", value=float(ensayo.df[xc].min()), key=f"xmin_{xc}")
    limites["xmax"] = c2.number_input("X máx", value=float(ensayo.df[xc].max()), key=f"xmax_{xc}")
    limites["ymin"] = c1.number_input("Y mín", value=float(ensayo.df[yc].min()), key=f"ymin_{yc}")
    limites["ymax"] = c2.number_input("Y máx", value=float(ensayo.df[yc].max()), key=f"ymax_{yc}")

st.sidebar.subheader("Stages")
todas = sorted(ensayo.df["stage"].unique().tolist())
# Conserva los stages elegidos que existan en este archivo
st.session_state["stages"] = [s for s in st.session_state.get("stages", todas) if s in todas]
stages = st.sidebar.multiselect("Stages a mostrar", todas, key="stages")
_fijar("modo", ["conjunto", "superpuesto"], "conjunto")
modo = st.sidebar.radio(
    "Modo",
    ["conjunto", "superpuesto"],
    key="modo",
    help="Conjunto: tiempo absoluto. Superpuesto: cada stage arranca en t = 0.",
)
desplazamiento = st.sidebar.number_input(
    "Separación vertical entre stages",
    key="desplazamiento",
    step=0.5,
    help="Solo aplica en modo superpuesto.",
)

st.sidebar.subheader("Unir stages")
with st.sidebar.expander("Desplazar cada stage"):
    st.caption(
        "Suma un valor al desplazamiento de cada stage en el eje mostrado (Desp. X o Desp. Y, "
        "después de intercambiar ejes), en las unidades de ese eje. Un valor positivo desplaza "
        "el stage hacia la derecha o hacia arriba; con «Invertir eje Y» el número sigue "
        "aumentando, aunque el stage se vea hacia abajo."
    )
    _fijar("eje_union", ["Y", "X"], "Y")
    eje_union = st.radio("Unir sobre el eje", ["Y", "X"], key="eje_union", horizontal=True)
    if st.button("Calcular unión automática"):
        st.session_state["ajustes_guardados"] = ajustes_union(
            ensayo, x, y, intercambiar, todas, eje=eje_union.lower()
        )
        st.session_state["version_ajuste"] = st.session_state.get("version_ajuste", 0) + 1

    base = st.session_state.get("ajustes_guardados", {})
    version = st.session_state.get("version_ajuste", 0)
    tabla = pd.DataFrame({
        "Stage": todas,
        "Desp. X": [base.get(s, (0.0, 0.0))[0] for s in todas],
        "Desp. Y": [base.get(s, (0.0, 0.0))[1] for s in todas],
    })
    # La clave cambia al recalcular o cargar configuración, así la tabla muestra los valores nuevos
    editada = st.data_editor(
        tabla, hide_index=True, disabled=["Stage"], key=f"ajustes_{version}"
    )

    st.markdown("**Ajuste por columna**")
    st.caption(
        "Suma un valor a una columna de los datos (p. ej. Deformación axial o Carga) en los "
        "stages elegidos. Un valor negativo resta. Afecta a los datos, no solo a la posición "
        "en el gráfico."
    )
    st.button("Seleccionar todas las stages", on_click=_seleccionar_todas_aj, args=(todas,))
    st.multiselect("Stages", todas, key="aj_stages")
    st.selectbox(
        "Columna", columnas_num, key="aj_col", format_func=lambda c: ejes.get(c, c)
    )
    st.number_input("Valor a sumar", key="aj_valor", value=0.0, step=0.1, format="%.3f")
    st.button("Agregar ajuste de columna", on_click=_agregar_ajuste_columna)

    lista_aj = st.session_state["ajustes_columna"]
    for i, a in enumerate(lista_aj):
        c1, c2 = st.columns([4, 1])
        c1.write(
            f"Stages {a['stages']}: {ejes.get(a['columna'], a['columna'])} {a['valor']:+g}"
        )
        c2.button(
            "Quitar",
            key=f"quitar_aj_{i}_{a['columna']}",
            on_click=_quitar_ajuste_columna,
            args=(i,),
        )
    if lista_aj:
        st.button("Quitar todos los ajustes de columna", on_click=_limpiar_ajustes_columna)

ajustes = {
    int(f["Stage"]): (float(f["Desp. X"]), float(f["Desp. Y"]))
    for _, f in editada.iterrows()
}
# Guarda los desplazamientos editados para reutilizarlos con otro archivo
st.session_state["ajustes_guardados"] = ajustes

st.sidebar.subheader("Filtro")
st.session_state.setdefault("mediana", 1)
mediana = st.sidebar.slider("Mediana móvil (1 = sin filtro)", 1, 21, key="mediana", step=2)

st.sidebar.subheader("Gráfica")
titulo = st.sidebar.text_input(
    "Título de la gráfica",
    placeholder="Ej.: Desp. axial vs t – Stage 2",
)
titulo_final = titulo.strip() or f"Gráfica {len(graficas) + 1}"

# --- Gráfica con la configuración actual ---
fig, avisos = graficar(
    ensayo, x, y,
    intercambiar=intercambiar,
    escala_x=escala_x, escala_y=escala_y,
    stages=stages or None, modo=modo,
    desplazamiento=desplazamiento, mediana=mediana,
    invertir_y=invertir_y, limites=limites or None, ajustes=ajustes,
)
fig.suptitle(titulo_final, fontweight="bold", y=1.02)
png_actual = _png(fig)

# Al pulsar el botón se guarda una copia de la figura (y su título) en el panel
if st.sidebar.button("Agregar al panel", type="primary"):
    graficas.append({
        "titulo": titulo_final,
        "archivo": _nombre_archivo(titulo_final),
        "png": png_actual,
    })
    st.sidebar.success(f"Añadida: {titulo_final}")

if st.sidebar.button("Limpiar panel"):
    graficas.clear()

# Exportar la configuración actual (ejes, escalas, stages, modo, desplazamientos, etc.)
cfg_actual = {
    "x": x, "y": y, "intercambiar": intercambiar,
    "escala_x": escala_x, "escala_y": escala_y, "invertir_y": invertir_y,
    "modo": modo, "desplazamiento": float(desplazamiento),
    "stages": [int(s) for s in stages], "mediana": int(mediana),
    "eje_union": eje_union,
    "ajustes": {str(k): list(v) for k, v in ajustes.items()},
    "ajustes_columna": st.session_state["ajustes_columna"],
}
st.sidebar.download_button(
    "Guardar configuración (.json)",
    json.dumps(cfg_actual, ensure_ascii=False, indent=2).encode("utf-8"),
    file_name="configuracion_gds.json",
    mime="application/json",
)

for aviso in avisos:
    st.warning(aviso)

st.subheader("Vista previa")
st.pyplot(fig, bbox_inches="tight")
plt.close(fig)
st.download_button(
    "Descargar figura (PNG)",
    png_actual,
    file_name=_nombre_archivo(titulo_final),
    mime="image/png",
)

st.subheader(f"Panel de gráficas ({len(graficas)})")
if not graficas:
    st.caption("Configura una gráfica, escribe su título y pulsa «Agregar al panel».")

columnas = st.columns(2)
for i, g in enumerate(graficas):
    with columnas[i % 2].container(border=True):
        st.markdown(f"**{g['titulo']}**")
        st.image(g["png"])
        c1, c2 = st.columns(2)
        c1.download_button(
            "Descargar PNG",
            g["png"],
            file_name=g["archivo"],
            mime="image/png",
            key=f"descarga_{i}_{g['archivo']}",
        )
        c2.button(
            "Eliminar",
            key=f"eliminar_{i}_{g['archivo']}",
            on_click=_eliminar,
            args=(i,),
        )

with st.expander("Resumen de lectura"):
    st.json(resumen(ensayo), expanded=True)
with st.expander("Datos"):
    df = ensayo.df
    f1, f2 = st.columns([1, 2])
    filtro_stages = f1.multiselect("Stages", todas, default=todas, key="filtro_stages")
    filtro_cols = f2.multiselect(
        "Filtrar por columnas",
        columnas_num,
        key="filtro_cols",
        format_func=lambda c: ejes.get(c, c),
    )
    mascara = df["stage"].isin(filtro_stages)
    for col in filtro_cols:
        serie = df[col]
        vmin, vmax = float(serie.min()), float(serie.max())
        if vmin == vmax:
            continue
        # La clave incluye el rango: si cambia el archivo, el filtro vuelve a abarcar todo
        rango = st.slider(
            ejes.get(col, col),
            vmin, vmax, (vmin, vmax),
            key=f"rango_{col}_{vmin:.6g}_{vmax:.6g}",
        )
        mascara &= serie.between(*rango)
    filtrado = df[mascara]
    st.caption(f"{len(filtrado)} de {len(df)} filas")
    st.dataframe(filtrado)
    st.download_button(
        "Descargar datos filtrados (CSV)",
        filtrado.to_csv(index=False).encode("utf-8"),
        file_name="datos_filtrados.csv",
        mime="text/csv",
    )
