"""
app.py - Interfaz web para graficar ensayos GDS, con varias gráficas simultáneas.

Ejecutar localmente:  streamlit run app.py
"""
import io
import re

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from gds_core import ESCALAS, ajustes_union, graficar, leer_gds, opciones_ejes, resumen

st.set_page_config(page_title="Visualizador GDS", layout="wide")
st.title("Visualizador de ensayos GDS")

archivo = st.sidebar.file_uploader("Archivo .gds", type=["gds", "csv"])
if archivo is None:
    st.info("Sube un archivo .gds para empezar.")
    st.stop()

try:
    ensayo = leer_gds(archivo.getvalue(), nombre=archivo.name.rsplit(".", 1)[0])
except ValueError as err:
    st.error(f"No se pudo leer el archivo: {err}")
    st.stop()

# Las gráficas guardadas pertenecen a un ensayo: si cambia el archivo, el panel se reinicia.
clave_archivo = (archivo.name, archivo.size)
if st.session_state.get("clave_archivo") != clave_archivo:
    st.session_state["clave_archivo"] = clave_archivo
    st.session_state["graficas"] = []
graficas = st.session_state["graficas"]


def _png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    return buf.getvalue()


def _nombre_archivo(titulo):
    base = re.sub(r"[^\w\- ]+", "", titulo).strip().replace(" ", "_")
    return f"{base or 'grafico'}.png"


def _eliminar(indice):
    st.session_state["graficas"].pop(indice)


ejes = opciones_ejes(ensayo)
claves = list(ejes)
etiquetas = [ejes[k] for k in claves]


def _indice(clave, por_defecto):
    return claves.index(clave) if clave in claves else por_defecto


st.sidebar.subheader("Ejes")
x = st.sidebar.selectbox(
    "Eje X", claves, index=_indice("t", 0), format_func=lambda k: ejes[k]
)
y = st.sidebar.selectbox(
    "Eje Y", claves, index=_indice("desp_axial", 0), format_func=lambda k: ejes[k]
)
intercambiar = st.sidebar.checkbox("Intercambiar X e Y")
escalas = list(ESCALAS)
escala_x = st.sidebar.radio("Escala X", escalas, horizontal=True)
escala_y = st.sidebar.radio("Escala Y", escalas, horizontal=True)
invertir_y = st.sidebar.checkbox(
    "Invertir eje Y (valores hacia abajo)",
    help="Útil para perfiles de profundidad: el origen queda arriba.",
)

# Eje mostrado en X e Y (después del intercambio)
xc, yc = (y, x) if intercambiar else (x, y)

st.sidebar.subheader("Zoom")
limites = {}
if st.sidebar.checkbox("Límites manuales"):
    c1, c2 = st.sidebar.columns(2)
    limites["xmin"] = c1.number_input("X mín", value=float(ensayo.df[xc].min()), key=f"xmin_{xc}")
    limites["xmax"] = c2.number_input("X máx", value=float(ensayo.df[xc].max()), key=f"xmax_{xc}")
    limites["ymin"] = c1.number_input("Y mín", value=float(ensayo.df[yc].min()), key=f"ymin_{yc}")
    limites["ymax"] = c2.number_input("Y máx", value=float(ensayo.df[yc].max()), key=f"ymax_{yc}")

st.sidebar.subheader("Stages")
todas = sorted(ensayo.df["stage"].unique().tolist())
stages = st.sidebar.multiselect("Stages a mostrar", todas, default=todas)
modo = st.sidebar.radio(
    "Modo",
    ["conjunto", "superpuesto"],
    help="Conjunto: tiempo absoluto. Superpuesto: cada stage arranca en t = 0.",
)
desplazamiento = 0.0
if modo == "superpuesto":
    desplazamiento = st.sidebar.number_input(
        "Separación vertical entre stages", value=0.0, step=0.5
    )

st.sidebar.subheader("Unir stages")
with st.sidebar.expander("Desplazar cada stage"):
    st.caption(
        "Suma un valor a cada stage, en las unidades del eje mostrado. "
        "Por ejemplo, para colocar un stage debajo de otro, usa Desp. Y "
        "con el valor del final del stage anterior."
    )
    eje_union = st.radio("Unir sobre el eje", ["Y", "X"], horizontal=True)
    if st.button("Calcular unión automática"):
        st.session_state["base_ajustes"] = ajustes_union(
            ensayo, x, y, intercambiar, todas, eje=eje_union.lower()
        )
        st.session_state["version_ajuste"] = st.session_state.get("version_ajuste", 0) + 1
    base = st.session_state.get("base_ajustes", {})
    version = st.session_state.get("version_ajuste", 0)
    tabla = pd.DataFrame({
        "Stage": todas,
        "Desp. X": [base.get(s, (0.0, 0.0))[0] for s in todas],
        "Desp. Y": [base.get(s, (0.0, 0.0))[1] for s in todas],
    })
    # La clave cambia al recalcular, así la tabla muestra los valores nuevos
    editada = st.data_editor(
        tabla, hide_index=True, disabled=["Stage"], key=f"ajustes_{version}"
    )
ajustes = {
    int(f["Stage"]): (float(f["Desp. X"]), float(f["Desp. Y"]))
    for _, f in editada.iterrows()
}

st.sidebar.subheader("Filtro")
mediana = st.sidebar.slider("Mediana móvil (1 = sin filtro)", 1, 21, 1, step=2)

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
fig.suptitle(titulo_final, fontweight="bold")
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

for aviso in avisos:
    st.warning(aviso)

st.subheader("Vista previa")
st.pyplot(fig)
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
    st.dataframe(ensayo.df)
