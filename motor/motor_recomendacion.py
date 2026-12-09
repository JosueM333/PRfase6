"""
Motor de recomendación de venta cruzada (Fase 6 - Despliegue).

Aplica las 9 reglas de asociación estables a un carrito y devuelve qué
productos sugerir antes de pagar. Solo usa la biblioteca estándar de Python,
para poder integrarlo en cualquier servicio sin dependencias.

Lógica:
  1. Una regla A -> B se dispara si el carrito tiene todos los productos de A
     y no tiene B.
  2. Si varias reglas recomiendan el mismo producto, se muestra la de mayor
     confianza (la que tiene más probabilidad de ser aceptada).
  3. Las sugerencias se ordenan por confianza y luego por lift, con un máximo
     de `max_sugerencias`.
  4. Lift >= 2 se presenta como combo promocional; el resto, como sugerencia
     antes de pagar (criterio definido en la Fase 5).

El grupo del piloto A/B se asigna de forma determinista con un hash del
identificador del cliente, de modo que un cliente siempre cae en el mismo grupo.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

DATOS = Path(__file__).resolve().parent.parent / "datos"

GRUPO_TRATAMIENTO = "tratamiento"
GRUPO_CONTROL = "control"


@dataclass(frozen=True)
class Regla:
    codigo: str
    antecedente: frozenset
    consecuente: frozenset
    antecedente_nombre: str
    consecuente_nombre: str
    confianza: float
    lift: float
    accion: str


@dataclass
class Sugerencia:
    producto_id: int
    producto: str
    porque: str
    regla: str
    confianza: float
    lift: float
    accion: str

    def a_dict(self):
        return asdict(self)


def fnv1a_32(texto: str) -> int:
    """Hash FNV-1a de 32 bits. La app web usa exactamente el mismo cálculo."""
    h = 0x811C9DC5
    for b in texto.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def asignar_grupo(usuario: str | int, porcentaje_tratamiento: int = 50) -> str:
    """Asigna el cliente a tratamiento (ve sugerencias) o control (no las ve)."""
    return GRUPO_TRATAMIENTO if fnv1a_32(str(usuario)) % 100 < porcentaje_tratamiento else GRUPO_CONTROL


class MotorRecomendacion:
    def __init__(self, reglas: Iterable[dict], catalogo: Iterable[dict], max_sugerencias: int = 3):
        self.catalogo = {int(p["id"]): p for p in catalogo}
        self.max_sugerencias = max_sugerencias
        self.reglas = [
            Regla(
                codigo=r["codigo"],
                antecedente=frozenset(int(x) for x in r["antecedente"]),
                consecuente=frozenset(int(x) for x in r["consecuente"]),
                antecedente_nombre=r["antecedente_nombre"],
                consecuente_nombre=r["consecuente_nombre"],
                confianza=float(r["confianza"]),
                lift=float(r["lift"]),
                accion=r["accion"],
            )
            for r in reglas
        ]
        # Orden fijo: primero la regla más confiable.
        self.reglas.sort(key=lambda r: (-r.confianza, -r.lift, r.codigo))

    @classmethod
    def desde_carpeta(cls, carpeta: Path = DATOS, **kw) -> "MotorRecomendacion":
        reglas = json.loads((carpeta / "reglas_estables.json").read_text(encoding="utf-8"))
        catalogo = json.loads((carpeta / "catalogo.json").read_text(encoding="utf-8"))
        return cls(reglas, catalogo, **kw)

    def ids_desde_nombres(self, nombres: Iterable[str]) -> list[int]:
        por_nombre = {p["nombre"].lower(): pid for pid, p in self.catalogo.items()}
        return [por_nombre[n.lower()] for n in nombres if n.lower() in por_nombre]

    def recomendar(self, carrito: Iterable[int]) -> list[Sugerencia]:
        carrito = {int(x) for x in carrito}
        elegidas: dict[frozenset, Sugerencia] = {}
        for r in self.reglas:
            if not r.antecedente <= carrito or r.consecuente <= carrito:
                continue
            if r.consecuente in elegidas:          # ya hay una regla más confiable para ese producto
                continue
            pid = next(iter(r.consecuente))
            elegidas[r.consecuente] = Sugerencia(
                producto_id=pid,
                producto=r.consecuente_nombre,
                porque=r.antecedente_nombre,
                regla=r.codigo,
                confianza=r.confianza,
                lift=r.lift,
                accion=r.accion,
            )
        sugerencias = sorted(elegidas.values(), key=lambda s: (-s.confianza, -s.lift, s.regla))
        return sugerencias[: self.max_sugerencias]

    def recomendar_para(self, usuario: str | int, carrito: Iterable[int], porcentaje_tratamiento: int = 50) -> dict:
        """Punto de entrada del servicio: respeta el grupo del piloto A/B."""
        grupo = asignar_grupo(usuario, porcentaje_tratamiento)
        sugerencias = self.recomendar(carrito) if grupo == GRUPO_TRATAMIENTO else []
        return {"usuario": str(usuario), "grupo": grupo, "sugerencias": [s.a_dict() for s in sugerencias]}


if __name__ == "__main__":
    motor = MotorRecomendacion.desde_carpeta()
    carrito = motor.ids_desde_nombres(["Organic Raspberries", "Organic Hass Avocado", "Large Lemon"])
    print("Carrito:", [motor.catalogo[i]["nombre"] for i in carrito])
    for s in motor.recomendar(carrito):
        print(f"  {s.regla}: sugerir {s.producto} porque lleva {s.porque} "
              f"(confianza {s.confianza:.0%}, lift {s.lift:.2f}, {s.accion})")
