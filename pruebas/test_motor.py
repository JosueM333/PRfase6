"""
Pruebas del motor y del piloto.   python -m unittest discover pruebas -v
"""
import json
import tempfile
import unittest
from pathlib import Path

from motor.motor_recomendacion import MotorRecomendacion, asignar_grupo, fnv1a_32
from motor import piloto

RAIZ = Path(__file__).resolve().parent.parent
MOTOR = MotorRecomendacion.desde_carpeta()
ID = lambda *n: MOTOR.ids_desde_nombres(n)


class PruebasMotor(unittest.TestCase):
    def test_carga_solo_reglas_estables(self):
        self.assertEqual(len(MOTOR.reglas), 9)
        self.assertNotIn("Organic Whole Milk", {r.antecedente_nombre for r in MOTOR.reglas})

    def test_carrito_vacio(self):
        self.assertEqual(MOTOR.recomendar([]), [])

    def test_regla_excluida_no_recomienda(self):
        self.assertEqual(MOTOR.recomendar(ID("Organic Whole Milk")), [])

    def test_regla_basica(self):
        s = MOTOR.recomendar(ID("Organic Fuji Apple"))
        self.assertEqual([x.producto for x in s], ["Banana"])
        self.assertEqual(s[0].accion, "combo")

    def test_no_sugiere_lo_que_ya_esta(self):
        s = MOTOR.recomendar(ID("Organic Raspberries", "Organic Strawberries"))
        self.assertNotIn("Organic Strawberries", [x.producto for x in s])

    def test_un_producto_una_sugerencia_con_la_regla_mas_confiable(self):
        s = MOTOR.recomendar(ID("Organic Hass Avocado", "Organic Raspberries", "Organic Baby Spinach"))
        bolsas = [x for x in s if x.producto == "Bag of Organic Bananas"]
        self.assertEqual(len(bolsas), 1)
        candidatas = [r for r in MOTOR.reglas if r.consecuente_nombre == "Bag of Organic Bananas"]
        self.assertEqual(bolsas[0].confianza, max(r.confianza for r in candidatas))

    def test_orden_por_confianza_y_maximo(self):
        s = MOTOR.recomendar([p for r in MOTOR.reglas for p in r.antecedente])
        self.assertLessEqual(len(s), 3)
        self.assertEqual([x.confianza for x in s], sorted((x.confianza for x in s), reverse=True))

    def test_grupo_control_sin_sugerencias(self):
        usuario = next(u for u in range(1000) if asignar_grupo(u) == "control")
        self.assertEqual(MOTOR.recomendar_para(usuario, ID("Organic Fuji Apple"))["sugerencias"], [])

    def test_grupo_estable_y_balanceado(self):
        self.assertEqual(asignar_grupo("u-77"), asignar_grupo("u-77"))
        tratados = sum(asignar_grupo(u) == "tratamiento" for u in range(20000)) / 20000
        self.assertAlmostEqual(tratados, 0.5, delta=0.02)

    def test_hash_fnv1a(self):
        self.assertEqual(fnv1a_32(""), 0x811C9DC5)
        self.assertEqual(fnv1a_32("a"), 0xE40C292C)

    def test_casos_compartidos_con_la_app(self):
        """Los mismos casos se verifican en la app web (pruebas/casos.json)."""
        casos = json.loads((RAIZ / "pruebas" / "casos.json").read_text(encoding="utf-8"))
        for c in casos:
            self.assertEqual([s.producto_id for s in MOTOR.recomendar(c["carrito"])], c["esperado"], c["nombre"])
        for u, g in casos[0]["grupos"].items():
            self.assertEqual(asignar_grupo(u), g)


class PruebasPiloto(unittest.TestCase):
    def test_registro_y_metricas(self):
        with tempfile.TemporaryDirectory() as d:
            arch = Path(d) / "eventos.csv"
            for g, t in [("control", 8), ("control", 10), ("tratamiento", 11), ("tratamiento", 12)]:
                piloto.registrar_evento({"usuario": "u", "grupo": g, "tipo": "pedido", "tamano_canasta": t}, arch)
            piloto.registrar_evento({"usuario": "u", "grupo": "tratamiento", "tipo": "impresion", "regla": "R1"}, arch)
            piloto.registrar_evento({"usuario": "u", "grupo": "tratamiento", "tipo": "aceptada", "regla": "R1"}, arch)
            m = piloto.metricas(piloto.leer_eventos(arch))
            self.assertEqual(m["canasta_control"], 9)
            self.assertEqual(m["canasta_tratamiento"], 11.5)
            self.assertEqual(m["tasa_aceptacion"], 1.0)

    def test_evento_invalido(self):
        with self.assertRaises(ValueError):
            piloto.registrar_evento({"tipo": "clic"}, Path(tempfile.gettempdir()) / "x.csv")

    def test_simulacion_no_alcanza_la_meta(self):
        lb = json.loads((RAIZ / "datos" / "linea_base.json").read_text(encoding="utf-8"))
        dist = json.loads((RAIZ / "datos" / "distribucion_sugerencias.json").read_text(encoding="utf-8"))
        r = piloto.simular_piloto(lb, dist, 1.0, pedidos_por_grupo=2000)
        self.assertFalse(r["cumple_meta"])            # ni con 100 % de aceptación (Fase 5)


if __name__ == "__main__":
    unittest.main()
