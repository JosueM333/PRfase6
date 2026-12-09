"""
Piloto A/B (Fase 6 - Monitoreo).

- registrar_evento(): guarda cada evento del piloto en registros/eventos.csv
- metricas(): calcula los indicadores por grupo a partir de ese registro
- simular_piloto(): proyecta el resultado del piloto con una tasa de aceptación supuesta
- decidir(): aplica los criterios de decisión del plan de despliegue

Solo biblioteca estándar.
"""
from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = RAIZ / "registros" / "eventos.csv"
CAMPOS = ["fecha", "usuario", "grupo", "pedido_id", "tipo", "regla", "producto_id", "tamano_canasta"]
TIPOS = {"impresion", "aceptada", "descartada", "pedido"}


def registrar_evento(evento: dict, archivo: Path = REGISTRO) -> dict:
    if evento.get("tipo") not in TIPOS:
        raise ValueError(f"Tipo de evento no válido: {evento.get('tipo')!r}. Use uno de {sorted(TIPOS)}.")
    fila = {c: evento.get(c, "") for c in CAMPOS}
    fila["fecha"] = fila["fecha"] or datetime.now(timezone.utc).isoformat(timespec="seconds")
    archivo.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not archivo.exists()
    with archivo.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if nuevo:
            w.writeheader()
        w.writerow(fila)
    return fila


def leer_eventos(archivo: Path = REGISTRO) -> list[dict]:
    if not archivo.exists():
        return []
    with archivo.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _media_var(xs):
    n = len(xs)
    if n == 0:
        return 0.0, 0.0, 0
    m = sum(xs) / n
    v = sum((x - m) ** 2 for x in xs) / (n - 1) if n > 1 else 0.0
    return m, v, n


def comparar_grupos(tam_control, tam_tratamiento):
    """Diferencia de medias con intervalo de confianza del 95 % (Welch)."""
    mc, vc, nc = _media_var(tam_control)
    mt, vt, nt = _media_var(tam_tratamiento)
    dif = mt - mc
    ee = math.sqrt(vc / nc + vt / nt) if nc and nt else float("nan")
    return {
        "canasta_control": mc, "canasta_tratamiento": mt,
        "pedidos_control": nc, "pedidos_tratamiento": nt,
        "diferencia": dif,
        "ic95": [dif - 1.96 * ee, dif + 1.96 * ee] if ee == ee else [None, None],
        "incremento_pct": (dif / mc * 100) if mc else None,
    }


def metricas(eventos: list[dict]) -> dict:
    tam = defaultdict(list)
    por_regla = defaultdict(lambda: {"impresiones": 0, "aceptadas": 0})
    imp = acep = 0
    for e in eventos:
        if e["tipo"] == "pedido":
            tam[e["grupo"]].append(float(e["tamano_canasta"]))
        elif e["tipo"] == "impresion":
            imp += 1
            por_regla[e["regla"]]["impresiones"] += 1
        elif e["tipo"] == "aceptada":
            acep += 1
            por_regla[e["regla"]]["aceptadas"] += 1
    res = comparar_grupos(tam["control"], tam["tratamiento"])
    res.update({
        "impresiones": imp,
        "aceptadas": acep,
        "tasa_aceptacion": acep / imp if imp else None,
        "por_regla": dict(por_regla),
    })
    return res


def _poisson(rng: random.Random, lam: float) -> int:
    if lam > 30:                                   # aproximación normal
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    l, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


def _canasta_base(rng: random.Random, media: float, desv: float) -> int:
    """1 + binomial negativa con la media y la desviación de la Fase 2."""
    m, v = media - 1, desv ** 2
    r = m * m / (v - m)
    return 1 + _poisson(rng, rng.gammavariate(r, m / r))


def simular_piloto(linea_base: dict, distribucion: dict, tasa_aceptacion: float,
                   pedidos_por_grupo: int = 20000, semilla: int = 42) -> dict:
    """
    Proyección, no medición. Cada pedido del grupo tratamiento recibe k sugerencias
    con la distribución real calculada sobre los 3,2 millones de pedidos 'prior';
    cada sugerencia se acepta con la tasa supuesta y suma un producto.
    """
    rng = random.Random(semilla)
    pk = distribucion["probabilidad_k_sugerencias"]
    media, desv = linea_base["canasta_media"], linea_base["desviacion_canasta"]

    def k_sugerencias():
        u, acum = rng.random(), 0.0
        for k, p in enumerate(pk):
            acum += p
            if u < acum:
                return k
        return len(pk) - 1

    control = [_canasta_base(rng, media, desv) for _ in range(pedidos_por_grupo)]
    tratamiento, imp, acep = [], 0, 0
    for _ in range(pedidos_por_grupo):
        k = k_sugerencias()
        a = sum(rng.random() < tasa_aceptacion for _ in range(k))
        imp, acep = imp + k, acep + a
        tratamiento.append(_canasta_base(rng, media, desv) + a)
    res = comparar_grupos(control, tratamiento)
    efecto = distribucion["techo_productos_por_pedido"] * tasa_aceptacion
    res.update({
        "tasa_aceptacion_supuesta": tasa_aceptacion,
        "impresiones": imp, "aceptadas": acep,
        "efecto_esperado": efecto,
        "canasta_proyectada": media + efecto,
        "meta_canasta": linea_base["meta_canasta"],
        "cumple_meta": media + efecto >= linea_base["meta_canasta"],
    })
    return res


def pedidos_necesarios(efecto: float, desviacion: float, alfa_z: float = 1.96, potencia_z: float = 0.8416) -> int:
    """Pedidos por grupo para detectar `efecto` en la canasta media (alfa 5 %, potencia 80 %)."""
    if efecto <= 0:
        return 0
    return math.ceil(2 * (alfa_z + potencia_z) ** 2 * desviacion ** 2 / efecto ** 2)


def decidir(res: dict) -> str:
    """Criterios del plan de despliegue."""
    lo, hi = res["ic95"]
    if lo is None:
        return "sin datos"
    if lo > 0:
        return "ampliar"          # efecto positivo demostrado
    if hi < 0:
        return "detener"          # las sugerencias reducen la canasta
    return "ajustar"              # sin efecto claro: ampliar reglas o extender el piloto


if __name__ == "__main__":
    datos = RAIZ / "datos"
    lb = json.loads((datos / "linea_base.json").read_text(encoding="utf-8"))
    dist = json.loads((datos / "distribucion_sugerencias.json").read_text(encoding="utf-8"))
    print(f"Línea base {lb['canasta_media']:.2f} | meta {lb['meta_canasta']:.2f} | "
          f"techo de las reglas {dist['techo_productos_por_pedido']:.3f} productos por pedido\n")
    print(f"{'Aceptación':>10} {'Control':>8} {'Tratam.':>8} {'Dif.':>7} {'IC 95 %':>18} {'Decisión':>24}")
    for t in (0.05, 0.10, 0.20, 1.0):
        r = simular_piloto(lb, dist, t)
        lo, hi = r["ic95"]
        print(f"{t:>10.0%} {r['canasta_control']:>8.2f} {r['canasta_tratamiento']:>8.2f} "
              f"{r['diferencia']:>+7.3f} [{lo:+.3f}, {hi:+.3f}] {decidir(r):>24}")
    print("\nPedidos por grupo necesarios para detectar el efecto en la canasta media:")
    for t in (0.05, 0.10, 0.20, 1.0):
        ef = dist["techo_productos_por_pedido"] * t
        print(f"  aceptación {t:>4.0%}: efecto {ef:.3f} -> {pedidos_necesarios(ef, lb['desviacion_canasta']):,} pedidos")
