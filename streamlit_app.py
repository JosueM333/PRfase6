"""
Canasta: piloto de venta cruzada (Fase 6) en Streamlit.

    streamlit run streamlit_app.py

Mismas pantallas que la app web de app/ (Tienda, Reglas, Piloto A/B y Plan de
despliegue), pero el motor corre directamente en Python con motor/.
Los eventos del piloto se guardan en la sesión y se descargan en CSV.
"""
from __future__ import annotations

import csv
import io
import json
import random
from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from motor import piloto
from motor.motor_recomendacion import DATOS, MotorRecomendacion, asignar_grupo

st.set_page_config(page_title="Canasta | Piloto de venta cruzada", page_icon="🛒", layout="wide")


# ---------------------------------------------------------------- datos

@st.cache_resource
def cargar():
    leer = lambda nombre: json.loads((DATOS / nombre).read_text(encoding="utf-8"))
    return {
        "motor": MotorRecomendacion.desde_carpeta(),
        "reglas": leer("reglas_estables.json"),
        "excluidas": leer("regla_excluida.json"),
        "catalogo": leer("catalogo.json"),
        "linea_base": leer("linea_base.json"),
        "distribucion": leer("distribucion_sugerencias.json"),
        "pedidos": leer("pedidos_ejemplo.json"),
    }


@st.cache_data(show_spinner="Simulando el piloto...")
def simular(tasa: float, n: int) -> dict:
    return piloto.simular_piloto(D["linea_base"], D["distribucion"], tasa, n, 42)


D = cargar()
MOTOR: MotorRecomendacion = D["motor"]
LB, DIST = D["linea_base"], D["distribucion"]
POR_ID = {p["id"]: p for p in D["catalogo"]}
ANTECEDENTES = {i for r in D["reglas"] for i in r["antecedente"]}

PASILLOS = {
    "fresh vegetables": "Verduras frescas", "fresh fruits": "Frutas frescas",
    "packaged vegetables fruits": "Frutas y verduras empacadas", "milk": "Leche",
    "water seltzer sparkling water": "Agua y agua con gas", "packaged cheese": "Quesos empacados",
    "fresh herbs": "Hierbas frescas", "soy lactosefree": "Soya y sin lactosa", "cream": "Crema",
    "packaged produce": "Productos frescos empacados", "frozen produce": "Frutas y verduras congeladas",
    "eggs": "Huevos", "butter": "Mantequilla", "fresh dips tapenades": "Salsas para untar", "bread": "Pan",
    "packaged poultry": "Aves empacadas", "oils vinegars": "Aceites y vinagres", "lunch meat": "Embutidos",
    "canned meals beans": "Conservas y fréjoles", "refrigerated": "Refrigerados", "soft drinks": "Gaseosas",
}
NOMBRES_EVENTO = {"impresion": "Sugerencia mostrada", "aceptada": "Sugerencia aceptada",
                  "descartada": "Sugerencia descartada", "pedido": "Pedido confirmado"}


# ---------------------------------------------------------------- formato (es-EC)

def num(n: float, d: int = 2) -> str:
    return f"{n:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def ent(n: float) -> str:
    return num(round(n), 0)


def pct(n: float, d: int = 0) -> str:
    return f"{num(n * 100, d)} %"


def signo(n: float, d: int = 2) -> str:
    return ("+" if n >= 0 else "−") + num(abs(n), d)


def pasillo(p: dict) -> str:
    return PASILLOS.get(p["pasillo"], p["pasillo"])


# ---------------------------------------------------------------- estado de la sesión

ss = st.session_state
ss.setdefault("usuario", "cliente-1042")
ss.setdefault("forzar", "Automático")
ss.setdefault("carrito", {})          # producto_id -> código de regla si se agregó por sugerencia
ss.setdefault("contador", 0)
ss.setdefault("pedido", None)         # {"id": ..., "mostradas": {regla: sugerencia}}
ss.setdefault("eventos", [])
ss.setdefault("contexto", "")
ss.setdefault("confirmado", None)


def nuevo_pedido():
    ss.contador += 1
    ss.pedido = {"id": f"P-{ss.contador:04d}", "mostradas": {}}


if ss.pedido is None:
    nuevo_pedido()


def grupo_actual() -> str:
    if ss.forzar == "Automático":
        return asignar_grupo(ss.usuario)
    return ss.forzar.lower()


def registrar(tipo: str, regla: str = "", producto_id="", tamano_canasta=""):
    ss.eventos.append({
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "usuario": ss.usuario, "grupo": grupo_actual(), "pedido_id": ss.pedido["id"],
        "tipo": tipo, "regla": regla, "producto_id": producto_id, "tamano_canasta": tamano_canasta,
    })


# ---------------------------------------------------------------- acciones

def al_cambiar_cliente():
    ss.usuario = ss.usuario.strip() or "cliente-1042"
    nuevo_pedido()


def alternar(pid: int, regla: str | None = None):
    if pid in ss.carrito:
        del ss.carrito[pid]
    else:
        ss.carrito[pid] = regla
    ss.contexto = ""
    ss.confirmado = None


def vaciar():
    ss.carrito = {}
    ss.contexto = ""


def cargar_pedido_real():
    ped = random.choice(D["pedidos"])
    ss.carrito = {pid: None for pid in ped}
    nuevo_pedido()
    ss.confirmado = None
    ss.contexto = (f"Cargado un pedido real del historial con {len(ped)} productos frecuentes. "
                   "Los productos poco frecuentes del pedido no están en este catálogo.")


def confirmar_pedido():
    agregados = 0
    for regla, s in ss.pedido["mostradas"].items():
        aceptada = ss.carrito.get(s["producto_id"]) == regla
        agregados += aceptada
        registrar("aceptada" if aceptada else "descartada", regla, s["producto_id"])
    n = len(ss.carrito)
    registrar("pedido", tamano_canasta=n)
    ss.confirmado = {"id": ss.pedido["id"], "productos": n, "agregados": agregados, "grupo": grupo_actual()}
    ss.carrito = {}
    ss.contexto = ""
    nuevo_pedido()


def sugerencias_actuales() -> list[dict]:
    if grupo_actual() == "control" or not ss.carrito:
        return []
    sugs = [s.a_dict() for s in MOTOR.recomendar(ss.carrito.keys())]
    for s in sugs:                                  # una impresión por regla y pedido
        if s["regla"] not in ss.pedido["mostradas"]:
            ss.pedido["mostradas"][s["regla"]] = s
            registrar("impresion", s["regla"], s["producto_id"])
    return sugs


# ---------------------------------------------------------------- cabecera y barra lateral

st.title("Canasta")
st.caption("Piloto de venta cruzada con datos públicos de Instacart · "
           f"motor en Python con {len(MOTOR.reglas)} reglas estables")

with st.sidebar:
    st.header("Cliente")
    st.text_input("Identificador del cliente", key="usuario", on_change=al_cambiar_cliente)
    st.radio("Grupo del piloto", ["Automático", "Tratamiento", "Control"], key="forzar",
             on_change=nuevo_pedido, horizontal=True)
    g = grupo_actual()
    st.markdown(f"**{'🟨 Tratamiento' if g == 'tratamiento' else '⬜ Control'}**  \n"
                + ("asignado por el identificador" if ss.forzar == "Automático" else "elegido a mano para la demo"))
    st.divider()
    st.caption("El grupo sale de un hash FNV-1a del identificador: el mismo cliente siempre cae en el "
               "mismo grupo. El grupo control no ve sugerencias.")

tienda, reglas, piloto_tab, plan = st.tabs(["Tienda", "Reglas", "Piloto A/B", "Plan de despliegue"])


# ================================================================ TIENDA

with tienda:
    col_cat, col_car = st.columns([2, 1], gap="large")

    with col_cat:
        cuenta: dict[str, int] = {}
        for p in D["catalogo"]:
            cuenta[p["pasillo"]] = cuenta.get(p["pasillo"], 0) + 1
        opciones = ["todos"] + sorted(cuenta, key=lambda k: -cuenta[k])
        f1, f2 = st.columns(2)
        sel_pasillo = f1.selectbox(
            "Pasillo", opciones,
            format_func=lambda k: f"Todos los productos ({len(D['catalogo'])})" if k == "todos"
            else f"{PASILLOS.get(k, k)} ({cuenta[k]})")
        busqueda = f2.text_input("Buscar producto", placeholder="Ej.: avocado").strip().lower()
        f3, f4 = st.columns(2)
        solo_reglas = f3.toggle("Solo productos que activan una sugerencia")
        f4.button("🔄 Cargar un pedido real", on_click=cargar_pedido_real, width="stretch")

        lista = [p for p in D["catalogo"]
                 if (sel_pasillo == "todos" or p["pasillo"] == sel_pasillo)
                 and (not solo_reglas or p["id"] in ANTECEDENTES)
                 and (not busqueda or busqueda in p["nombre"].lower() or busqueda in pasillo(p).lower())]

        st.caption(ss.contexto or
                   f"{len(lista)} de los {len(D['catalogo'])} productos más comprados, ordenados por frecuencia. "
                   "🏷️ indica que el producto activa una sugerencia.")

        if not lista:
            st.info("Ningún producto coincide con la búsqueda. Prueba con otro nombre o elige otro pasillo.")
        columnas = st.columns(3)
        for i, p in enumerate(lista):
            with columnas[i % 3].container(border=True):
                en = p["id"] in ss.carrito
                marca = "🏷️ " if p["id"] in ANTECEDENTES else ""
                st.markdown(f"**{marca}{p['nombre']}**  \n:gray[{pasillo(p)}]")
                st.button("✓ En el carrito" if en else "➕ Agregar", key=f"prod-{p['id']}",
                          on_click=alternar, args=(p["id"],), type="secondary" if en else "primary",
                          width="stretch")

    with col_car:
        if ss.confirmado:
            c = ss.confirmado
            st.success(f"**Pedido {c['id']} confirmado.** {c['productos']} productos, "
                       f"{c['agregados']} agregados por sugerencia, grupo "
                       f"{'tratamiento' if c['grupo'] == 'tratamiento' else 'control'}. "
                       "Quedó en el registro del piloto (pestaña Piloto A/B).")

        n = len(ss.carrito)
        cab1, cab2 = st.columns([3, 1])
        cab1.subheader(f"🛒 Carrito · {n} {'producto' if n == 1 else 'productos'}")
        if n:
            cab2.button("Vaciar", on_click=vaciar)
        if not n:
            st.caption("Agrega productos del catálogo o carga un pedido real.")
        for pid, regla in list(ss.carrito.items()):
            l1, l2 = st.columns([5, 1])
            l1.markdown(("🏷️ " if regla else "") + POR_ID[pid]["nombre"])
            l2.button("✕", key=f"quitar-{pid}", on_click=alternar, args=(pid,), help="Quitar")

        sugs = sugerencias_actuales()
        if grupo_actual() == "control":
            st.info("Este cliente está en el grupo de control y no ve sugerencias. Su canasta sirve para comparar.")
        elif n and not sugs:
            st.caption("Ningún producto del carrito activa una regla. Prueba con uno marcado con 🏷️.")
        elif sugs:
            st.markdown("#### Para completar tu canasta")
            for s in sugs:
                with st.container(border=True):
                    tomada = ss.carrito.get(s["producto_id"]) == s["regla"]
                    st.markdown(f"### {num(s['confianza'] * 100, 0)} %\n"
                                f"**{s['producto']}**  \n"
                                f"de los pedidos con {s['porque']} también lo llevan")
                    st.caption(f"Combo: {num(s['lift'], 1)} veces más frecuente juntos"
                               if s["accion"] == "combo" else "Sugerencia antes de pagar")
                    st.button("✓ Agregado" if tomada else "➕ Agregar", key=f"sug-{s['regla']}",
                              on_click=alternar, args=(s["producto_id"], s["regla"]),
                              disabled=s["producto_id"] in ss.carrito and not tomada,
                              width="stretch")

        st.button(f"Pagar pedido ({n} {'producto' if n == 1 else 'productos'})", type="primary",
                  disabled=n == 0, on_click=confirmar_pedido, width="stretch")


# ================================================================ REGLAS

with reglas:
    st.header("Reglas en uso")
    excl = ", ".join(f"{r['antecedente_nombre']} → {r['consecuente_nombre']}" for r in D["excluidas"])
    st.write(f"El motor usa las {len(D['reglas'])} reglas que se sostuvieron en datos nuevos durante la "
             f"Fase 5. La regla {excl} quedó fuera.")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Reglas en uso", len(D["reglas"]))
    m2.metric("Pedidos con al menos una sugerencia", pct(DIST["pedidos_con_sugerencia"], 1))
    m3.metric("Productos extra por pedido (máximo)", num(DIST["techo_productos_por_pedido"], 3),
              f"{signo(DIST['techo_productos_por_pedido'] / LB['canasta_media'] * 100, 1)} %")
    m4.metric("Productos distintos recomendados", len({r["consecuente_nombre"] for r in D["reglas"]}))

    filas = []
    for r, excluida in [(r, False) for r in D["reglas"]] + [(r, True) for r in D["excluidas"]]:
        filas.append({
            "Regla": r["codigo"],
            "Si el carrito tiene": r["antecedente_nombre"],
            "Se sugiere": r["consecuente_nombre"],
            "Confianza": r["confianza"] * 100,
            "Lift": r["lift"],
            "Lift en train": r["lift_train"],
            "Se muestra en cada 1.000 pedidos": None if excluida else r["mostradas_por_1000"],
            "Formato": (f"Excluida. {r['motivo']}" if excluida
                        else "Combo promocional" if r["accion"] == "combo" else "Sugerencia antes de pagar"),
        })
    st.dataframe(
        pd.DataFrame(filas), hide_index=True, width="stretch",
        column_config={
            "Confianza": st.column_config.ProgressColumn("Confianza", format="%.1f %%", min_value=0, max_value=40),
            "Lift": st.column_config.NumberColumn(format="%.2f"),
            "Lift en train": st.column_config.NumberColumn(format="%.2f"),
            "Se muestra en cada 1.000 pedidos": st.column_config.NumberColumn(format="%.1f"),
        })
    st.caption("Confianza y lift recalculados sobre los 3,2 millones de pedidos del historial. La barra de "
               "confianza llega hasta 40 %. «Se muestra» cuenta las veces que la regla es la elegida para su "
               "producto: si dos reglas recomiendan lo mismo, se muestra la de mayor confianza. Formato: combo "
               "promocional si el lift es 2 o más; si no, sugerencia antes de pagar.")


# ================================================================ PILOTO A/B

def eje_canasta(tasa: float) -> str:
    """Regla horizontal con la canasta actual, la proyección, el techo y la meta."""
    W, x0, x1, y, lo, hi = 720, 24, 696, 82, 10.0, 10.7
    X = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)
    proy = LB["canasta_media"] + DIST["techo_productos_por_pedido"] * tasa
    techo = LB["canasta_media"] + DIST["techo_productos_por_pedido"]
    s = [f'<line x1="{x0}" x2="{x1}" y1="{y}" y2="{y}" stroke="#d3dbcf" stroke-width="6" stroke-linecap="round"/>',
         f'<line x1="{X(LB["canasta_media"])}" x2="{X(proy)}" y1="{y}" y2="{y}" stroke="#ffd13b" stroke-width="6"/>',
         f'<line x1="{X(proy)}" x2="{X(LB["meta_canasta"])}" y1="{y}" y2="{y}" stroke="#a8204b" '
         'stroke-width="1.5" stroke-dasharray="3 4"/>']
    for i in range(8):
        v = lo + i / 10
        s.append(f'<line x1="{X(v)}" x2="{X(v)}" y1="{y + 6}" y2="{y + 11}" stroke="#4b6154"/>'
                 f'<text x="{X(v)}" y="{y + 26}" text-anchor="middle" font-size="12" fill="#4b6154">{num(v, 1)}</text>')
    punteada = 'stroke-dasharray="4 3"'
    for v, txt, fuerte in [(LB["canasta_media"], "Hoy", True), (techo, "Techo con 100 % de aceptación", False),
                           (LB["meta_canasta"], "Meta +5 %", True)]:
        s.append(f'<line x1="{X(v)}" x2="{X(v)}" y1="{y - 26}" y2="{y + 6}" stroke="#1e3a2b" '
                 f'stroke-width="{2.5 if fuerte else 1.5}" {"" if fuerte else punteada}/>'
                 f'<text x="{X(v)}" y="{y - 44}" text-anchor="middle" font-size="12" fill="#4b6154">{txt}</text>'
                 f'<text x="{X(v)}" y="{y - 30}" text-anchor="middle" font-size="14" font-weight="700" '
                 f'fill="#1e3a2b">{num(v)}</text>')
    px = X(proy)
    s.append(f'<path transform="translate({px} {y})" d="M0 -9 L9 0 L0 9 L-9 0Z" fill="#ffd13b" '
             'stroke="#1e3a2b" stroke-width="1.5"/>')
    s.append(f'<text x="{min(max(px, x0 + 160), x1 - 160)}" y="{y + 50}" text-anchor="middle" font-size="13" '
             f'font-weight="700" fill="#1e3a2b">Proyección con {pct(tasa)} de aceptación: {num(proy)}</text>')
    return ('<div style="background:#f6f8f3;border-radius:8px;padding:8px 4px">'
            f'<svg viewBox="0 0 {W} 150" width="100%" role="img" aria-label="Canasta actual, proyección, techo y meta">'
            + "".join(s) + "</svg></div>")


with piloto_tab:
    st.header("Piloto A/B")
    st.write("La mitad de los clientes del piloto ve sugerencias antes de pagar y la otra mitad no. "
             "La diferencia de canasta entre ambos grupos es el efecto real de las reglas.")

    c_ctrl, c_res = st.columns([1, 2.4], gap="large")
    with c_ctrl:
        st.subheader("Simular el piloto")
        st.caption("Proyección, no medición. Cada pedido recibe las sugerencias que le tocarían según los "
                   "3,2 millones de pedidos reales; la tasa de aceptación es un supuesto.")
        tasa = st.slider("Tasa de aceptación supuesta (%)", 1, 100, 10) / 100
        n_ped = st.radio("Pedidos por grupo", [20_000, 100_000, 200_000], index=0,
                         format_func=ent, horizontal=True)

    with c_res:
        r = simular(tasa, n_ped)
        necesarios = piloto.pedidos_necesarios(r["efecto_esperado"], LB["desviacion_canasta"])
        st.caption("Canasta media, productos por pedido")
        st.markdown(eje_canasta(tasa), unsafe_allow_html=True)
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Control", num(r["canasta_control"]), help="productos por pedido")
        k2.metric("Tratamiento", num(r["canasta_tratamiento"]),
                  help=f"{ent(r['aceptadas'])} sugerencias aceptadas de {ent(r['impresiones'])}")
        k3.metric("Diferencia", signo(r["diferencia"]),
                  help=f"IC 95 %: {signo(r['ic95'][0])} a {signo(r['ic95'][1])}")
        k4.metric("Pedidos necesarios por grupo", ent(necesarios),
                  help=f"para detectar {signo(r['efecto_esperado'], 3)} productos con 80 % de potencia")
        st.caption(f"IC 95 % de la diferencia: {signo(r['ic95'][0])} a {signo(r['ic95'][1])} · "
                   f"{ent(r['aceptadas'])} sugerencias aceptadas de {ent(r['impresiones'])}")

        decision = {
            "ampliar": f"**Decisión según el plan: ampliar.** Con {ent(n_ped)} pedidos por grupo, el aumento de "
                       "la canasta se distingue de 0.",
            "ajustar": f"**Decisión según el plan: ajustar o extender.** Con {ent(n_ped)} pedidos por grupo, la "
                       "diferencia no se distingue de 0. Por eso el piloto usa la tasa de aceptación como indicador "
                       "principal: se mide en cada sugerencia y necesita muchos menos pedidos.",
            "detener": "**Decisión según el plan: detener.** La canasta del grupo tratamiento queda por debajo de "
                       "la de control.",
        }.get(piloto.decidir(r), "Sin datos.")
        meta = (" La canasta proyectada alcanza la meta." if r["cumple_meta"] else
                f" En cualquier caso, la canasta proyectada ({num(r['canasta_proyectada'])}) no llega a la meta de "
                f"{num(LB['meta_canasta'])}: las 9 reglas no bastan ni con 100 % de aceptación.")
        st.info(decision + meta)

    st.divider()
    st.subheader("Registro de esta sesión")
    ev = ss.eventos
    if not ev:
        st.caption("Aún no hay eventos. Cada pedido que hagas en la pestaña Tienda aparece aquí con sus sugerencias.")
    else:
        m = piloto.metricas(ev)
        media = lambda v, k: (num(v) if m[k] else "–")
        s1, s2, s3, s4, s5 = st.columns(5)
        s1.metric("Canasta media, control", media(m["canasta_control"], "pedidos_control"),
                  help=f"{m['pedidos_control']} pedidos")
        s2.metric("Canasta media, tratamiento", media(m["canasta_tratamiento"], "pedidos_tratamiento"),
                  help=f"{m['pedidos_tratamiento']} pedidos")
        s3.metric("Sugerencias mostradas", m["impresiones"])
        s4.metric("Aceptadas", m["aceptadas"])
        s5.metric("Tasa de aceptación", pct(m["tasa_aceptacion"]) if m["tasa_aceptacion"] is not None else "–",
                  help="las pendientes se cuentan al confirmar")

        tabla = pd.DataFrame([{
            "Fecha (UTC)": e["fecha"], "Pedido": e["pedido_id"], "Cliente": e["usuario"],
            "Grupo": e["grupo"].capitalize(), "Evento": NOMBRES_EVENTO[e["tipo"]], "Regla": e["regla"],
            "Producto": POR_ID.get(e["producto_id"], {}).get("nombre", e["producto_id"]) if e["producto_id"] != "" else "",
            "Productos": str(e["tamano_canasta"]),
        } for e in reversed(ev)])
        st.dataframe(tabla, hide_index=True, width="stretch")

        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=piloto.CAMPOS, quoting=csv.QUOTE_ALL)
        w.writeheader()
        w.writerows(ev)
        st.download_button("⬇️ Descargar registro (CSV)", buf.getvalue().encode("utf-8"),
                           "eventos_piloto.csv", "text/csv")
        st.caption(f"{len(ev)} eventos en esta sesión. En Streamlit el registro vive en la sesión del "
                   "navegador: descárgalo antes de cerrar la pestaña.")


# ================================================================ PLAN

with plan:
    st.header("Plan de despliegue")
    st.write("Las reglas se ponen en producción como un piloto controlado. Con las 9 reglas el techo es de "
             "+3,0 % en la canasta, por debajo de la meta de +5 %, así que el plan mide el efecto real y amplía "
             "las reglas en paralelo.")

    etapas = [
        ("1. Integración", "Semanas 1 y 2",
         "El checkout llama al motor (`MotorRecomendacion.recomendar_para`) con el cliente y su carrito. Se "
         "ejecutan las pruebas del motor y se confirma que responde en menos de 100 ms."),
        ("2. Piloto A/B", "Semanas 3 a 10",
         "Participa el 10 % de los clientes. Un hash del identificador los reparte en tratamiento y control, "
         "siempre en el mismo grupo. Cada sugerencia mostrada, aceptada o descartada y cada pedido quedan registrados."),
        ("3. Decisión", "Semana 11",
         "Si el intervalo de confianza de la diferencia de canasta queda por encima de 0, se amplía. Si queda por "
         "debajo, se detiene. Si incluye el 0, se ajusta el formato o se extiende el piloto."),
        ("4. Ampliación gradual", "Semanas 12 a 20",
         "25 %, 50 % y 100 % de los clientes, revisando los indicadores en cada paso. Se mantiene un grupo de "
         "control pequeño para seguir midiendo."),
        ("5. Mantenimiento", "Cada mes",
         "Se recalculan las reglas con los pedidos nuevos (`preparar_datos.py`) y se retira toda regla cuyo lift "
         "baje de 1,5."),
    ]
    for col, (titulo, cuando, texto) in zip(st.columns(len(etapas)), etapas):
        with col.container(border=True):
            st.markdown(f"**{titulo}**  \n:gray[{cuando}]")
            st.write(texto)

    st.subheader("Qué se monitorea")
    st.table(pd.DataFrame([
        ["Tasa de aceptación", "Sugerencias aceptadas entre sugerencias mostradas", "10 % o más",
         "Por debajo de 5 %: revisar el texto y el lugar de la sugerencia"],
        ["Diferencia de canasta", "Canasta media de tratamiento menos la de control, con intervalo de confianza "
         "del 95 %", "Mayor que 0", "Menor que 0: detener el piloto"],
        ["Cobertura", "Pedidos que reciben al menos una sugerencia", pct(DIST["pedidos_con_sugerencia"]),
         "Si baja, recalcular las reglas antes del mes"],
        ["Estabilidad de cada regla", "Lift recalculado con los pedidos del último mes", "Mayor que 1,5",
         "Retirar la regla del motor"],
        ["Tiempo de respuesta", "Tiempo de respuesta del motor", "Menos de 100 ms",
         "Mostrar el checkout sin sugerencias"],
    ], columns=["Indicador", "Cómo se calcula", "Referencia", "Si se sale de la referencia"]).set_index("Indicador"))

    a, b = st.columns(2)
    with a:
        st.subheader("Cómo acercarse al +5 %")
        st.markdown("Las reglas actuales solo recomiendan tres productos y llegan a uno de cada cuatro pedidos. "
                    "En paralelo al piloto se generan reglas nuevas:\n\n"
                    "- Soporte de 0,005: pasan de 102 a 252 productos candidatos.\n"
                    "- Reglas por pasillo, para recomendar categorías y no solo productos.\n"
                    "- Combos de dos productos para clientes que no llevan ninguno de los dos.")
    with b:
        st.subheader("Riesgos")
        st.markdown("- Las reglas miden qué se compra junto, no qué hace comprar más. Solo el piloto mide el efecto.\n"
                    "- Ocho de las nueve reglas recomiendan bananas: el cliente puede ignorar una sugerencia repetida.\n"
                    "- Sin precios ni márgenes no se puede estimar el ingreso adicional.\n"
                    "- Con tasas bajas de aceptación, el efecto en la canasta necesita muchos pedidos para medirse.")
