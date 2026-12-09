"""
Fase 6 - Paso 1: preparar los artefactos de despliegue.

Lee los archivos que generó el notebook de Colab (Fases 3 a 5) y deja en
datos/ todo lo que usan el motor de recomendación y la aplicación web:

  reglas_estables.csv / .json   9 reglas que pasaron la validación de la Fase 5
  regla_excluida.json           regla descartada y el motivo
  catalogo.json                 102 productos frecuentes (id, nombre, pasillo, departamento, soporte)
  linea_base.json               canasta media actual y meta del +5 %
  distribucion_sugerencias.json cuántas sugerencias recibe cada pedido con las 9 reglas
  pedidos_ejemplo.json          pedidos reales del historial 'prior' para la demo
  ../app/datos.js               lo mismo, empaquetado para abrir la app sin servidor

Uso:
    python preparar_datos.py --entrada ruta/a/Creados

La carpeta de entrada debe tener: reglas_escenario_A.csv, evaluacion_fase5.csv,
productos_frecuentes.csv, linea_base.csv y matriz_transacciones.npz.
Requiere numpy, pandas y scipy (los mismos de Colab).
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp

RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ / "datos"
APP = RAIZ / "app"

LIFT_COMBO = 2.0          # criterio del equipo (Fase 5): lift >= 2 -> combo promocional
SEMILLA = 7


def accion(lift):
    return "combo" if lift >= LIFT_COMBO else "sugerencia"


def main(entrada: Path):
    DATOS.mkdir(exist_ok=True)

    # 1. Catálogo de productos frecuentes (mismo orden que las columnas de la matriz)
    pf = pd.read_csv(entrada / "productos_frecuentes.csv")
    catalogo = [
        {
            "id": int(r.product_id),
            "nombre": r.product_name,
            "pasillo": r.aisle,
            "departamento": r.department,
            "soporte": round(float(r.soporte), 6),
        }
        for r in pf.itertuples()
    ]
    id_por_nombre = {p["nombre"]: p["id"] for p in catalogo}

    # 2. Reglas: Escenario A + resultado de la validación de la Fase 5
    reglas = pd.read_csv(entrada / "reglas_escenario_A.csv")
    ev = pd.read_csv(entrada / "evaluacion_fase5.csv")
    reglas["regla"] = reglas["antecedente"] + " → " + reglas["consecuente"]
    reglas = reglas.merge(ev, on="regla", how="left", validate="one_to_one")
    if reglas["estable"].isna().any():
        raise SystemExit("Hay reglas sin evaluación en evaluacion_fase5.csv")

    def a_dict(r, codigo):
        return {
            "codigo": codigo,
            "antecedente": [id_por_nombre[n] for n in r.antecedente.split(" + ")],
            "consecuente": [id_por_nombre[n] for n in r.consecuente.split(" + ")],
            "antecedente_nombre": r.antecedente,
            "consecuente_nombre": r.consecuente,
            "soporte": round(float(r.support), 6),
            "confianza": round(float(r.conf_total), 6),
            "lift": round(float(r.lift_total), 6),
            "confianza_train": round(float(r.conf_train), 6),
            "lift_train": round(float(r.lift_train), 6),
            "pedidos_objetivo": int(r.pedidos_objetivo),
            "accion": accion(r.lift),
        }

    reglas = reglas.sort_values("lift", ascending=False).reset_index(drop=True)
    estables = reglas[reglas["estable"].astype(bool)]
    excluidas = reglas[~reglas["estable"].astype(bool)]
    lista = [a_dict(r, f"R{i + 1}") for i, r in enumerate(estables.itertuples())]
    excl = [a_dict(r, "X1") | {
        "motivo": f"Lift en train de {r.lift_train:.3f}, por debajo del umbral de 1,5.".replace(".", ",", 1)
    } for r in excluidas.itertuples()]

    # 3. Línea base
    lb = pd.read_csv(entrada / "linea_base.csv", index_col=0)["valor"]
    linea_base = {
        "pedidos_prior": int(lb["N_transacciones"]),
        "canasta_media": float(lb["tam_medio_canasta"]),
        "meta_canasta": float(lb["meta_canasta"]),
        "desviacion_canasta": 7.53,            # Fase 2
    }

    # 4. Cuántas sugerencias recibe cada pedido real con las 9 reglas (matriz de la Fase 3)
    X = sp.load_npz(entrada / "matriz_transacciones.npz").tocsc()
    if X.shape[1] != len(catalogo):
        raise SystemExit("La matriz no coincide con productos_frecuentes.csv")
    col = {p["id"]: i for i, p in enumerate(catalogo)}

    def marca(pid):
        return np.asarray(X[:, col[pid]].todense()).ravel().astype(bool)

    marcas = {pid: marca(pid) for r in lista for pid in r["antecedente"] + r["consecuente"]}
    # El motor muestra una sugerencia por producto recomendado: la de mayor confianza.
    usada = {}
    for r in sorted(lista, key=lambda r: (-r["confianza"], -r["lift"])):
        dispara = np.logical_and.reduce([marcas[p] for p in r["antecedente"]])
        dispara &= ~np.logical_and.reduce([marcas[p] for p in r["consecuente"]])
        c = r["consecuente"][0]
        previa = usada.get(c, np.zeros(X.shape[0], bool))
        r["mostradas_por_1000"] = round(float((dispara & ~previa).mean() * 1000), 2)
        usada[c] = previa | dispara
    k = sum(v.astype(int) for v in usada.values())
    dist = (np.bincount(k, minlength=4) / len(k)).tolist()
    techo = float(k.mean())
    distribucion = {
        "probabilidad_k_sugerencias": [round(x, 6) for x in dist],
        "techo_productos_por_pedido": round(techo, 6),
        "pedidos_con_sugerencia": round(float((k > 0).mean()), 6),
        "por_producto_recomendado": {
            next(p["nombre"] for p in catalogo if p["id"] == c): round(float(v.mean()), 6)
            for c, v in usada.items()
        },
    }
    # Métricas en el historial completo (conf_total, lift_total) porque son las más estables.
    (DATOS / "reglas_estables.json").write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(lista).drop(columns=["antecedente", "consecuente"]).assign(
        antecedente_id=[r["antecedente"][0] for r in lista],
        consecuente_id=[r["consecuente"][0] for r in lista],
    ).to_csv(DATOS / "reglas_estables.csv", index=False)
    (DATOS / "regla_excluida.json").write_text(json.dumps(excl, ensure_ascii=False, indent=2), encoding="utf-8")

    # 5. Pedidos reales de ejemplo (solo productos frecuentes)
    Xr = X.tocsr()
    rng = np.random.default_rng(SEMILLA)
    con = rng.choice(np.flatnonzero(k > 0), 160, replace=False)
    sin = rng.choice(np.flatnonzero((k == 0) & (np.diff(Xr.indptr) >= 2)), 40, replace=False)
    ejemplos = [
        [catalogo[j]["id"] for j in Xr.indices[Xr.indptr[i]:Xr.indptr[i + 1]]]
        for i in rng.permutation(np.concatenate([con, sin]))
    ]

    for nombre, obj in [("catalogo", catalogo), ("linea_base", linea_base),
                        ("distribucion_sugerencias", distribucion), ("pedidos_ejemplo", ejemplos)]:
        (DATOS / f"{nombre}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

    paquete = {"reglas": lista, "excluidas": excl, "catalogo": catalogo, "lineaBase": linea_base,
               "distribucion": distribucion, "pedidosEjemplo": ejemplos}
    (APP / "datos.js").write_text(
        "// Generado por preparar_datos.py. No editar a mano.\nwindow.DATOS = "
        + json.dumps(paquete, ensure_ascii=False) + ";\n", encoding="utf-8")

    print(f"Reglas estables: {len(lista)} | excluidas: {len(excl)}")
    print(f"Techo con las reglas estables: {techo:.3f} productos por pedido "
          f"({techo / linea_base['canasta_media']:.2%})")
    print(f"Pedidos con al menos una sugerencia: {(k > 0).mean():.2%}")
    print("Archivos escritos en", DATOS)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entrada", type=Path, default=RAIZ / "Creados")
    main(ap.parse_args().entrada)
