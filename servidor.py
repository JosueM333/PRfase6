"""
Servidor del despliegue (Fase 6). Solo biblioteca estándar.

    python servidor.py              -> http://localhost:8000
    python servidor.py --puerto 9000

Sirve la aplicación web (carpeta app/) y expone el motor como API:

  GET  /api/salud                          estado del servicio y número de reglas
  GET  /api/reglas                         reglas estables y regla excluida
  POST /api/recomendar   {"usuario": "u-1", "carrito": [27966, 47209]}
  POST /api/evento       {"usuario": "u-1", "grupo": "tratamiento", "tipo": "aceptada", ...}
  GET  /api/metricas                       indicadores del piloto según registros/eventos.csv
"""
import argparse
import json
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from motor.motor_recomendacion import MotorRecomendacion, DATOS
from motor import piloto

RAIZ = Path(__file__).resolve().parent
MOTOR = MotorRecomendacion.desde_carpeta()
EXCLUIDAS = json.loads((DATOS / "regla_excluida.json").read_text(encoding="utf-8"))
PORCENTAJE_TRATAMIENTO = 50


class Manejador(SimpleHTTPRequestHandler):
    def _json(self, datos, estado=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(estado)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _leer(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path == "/api/salud":
            return self._json({"estado": "ok", "reglas": len(MOTOR.reglas)})
        if self.path == "/api/reglas":
            return self._json({"estables": json.loads((DATOS / "reglas_estables.json").read_text(encoding="utf-8")),
                               "excluidas": EXCLUIDAS})
        if self.path == "/api/metricas":
            return self._json(piloto.metricas(piloto.leer_eventos()))
        return super().do_GET()

    def do_POST(self):
        try:
            datos = self._leer()
        except json.JSONDecodeError:
            return self._json({"error": "El cuerpo de la petición no es JSON válido."}, 400)
        if self.path == "/api/recomendar":
            if "usuario" not in datos or not isinstance(datos.get("carrito"), list):
                return self._json({"error": "Envíe 'usuario' y 'carrito' (lista de product_id)."}, 400)
            res = MOTOR.recomendar_para(datos["usuario"], datos["carrito"], PORCENTAJE_TRATAMIENTO)
            if datos.get("grupo") in ("tratamiento", "control"):     # forzado desde la demo
                res["grupo"] = datos["grupo"]
                res["sugerencias"] = ([s.a_dict() for s in MOTOR.recomendar(datos["carrito"])]
                                      if datos["grupo"] == "tratamiento" else [])
            return self._json(res)
        if self.path == "/api/evento":
            try:
                return self._json(piloto.registrar_evento(datos))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        return self._json({"error": f"Ruta no encontrada: {self.path}"}, 404)

    def log_message(self, formato, *args):
        if self.path.startswith("/api/"):
            super().log_message(formato, *args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=8000)
    ap.add_argument("--sin-navegador", action="store_true")
    a = ap.parse_args()
    servidor = ThreadingHTTPServer(("127.0.0.1", a.puerto), partial(Manejador, directory=str(RAIZ / "app")))
    url = f"http://localhost:{a.puerto}"
    print(f"Motor cargado con {len(MOTOR.reglas)} reglas estables.")
    print(f"Aplicación en {url}  (Ctrl+C para detener)")
    if not a.sin_navegador:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")


if __name__ == "__main__":
    main()
