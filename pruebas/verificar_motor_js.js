// Verifica que app/motor.js da los mismos resultados que el motor en Python.
// Uso: node pruebas/verificar_motor_js.js
const fs = require("fs"), path = require("path");
const raiz = path.join(__dirname, "..");
const Motor = require(path.join(raiz, "app", "motor.js"));
const reglas = JSON.parse(fs.readFileSync(path.join(raiz, "datos", "reglas_estables.json"), "utf8"));
const casos = JSON.parse(fs.readFileSync(path.join(__dirname, "casos.json"), "utf8"));
const motor = Motor.crearMotor(reglas);
let fallos = 0;
for (const c of casos) {
  const obtenido = motor.recomendar(c.carrito).map((s) => s.producto_id);
  if (JSON.stringify(obtenido) !== JSON.stringify(c.esperado)) { fallos++; console.log("FALLA", c.nombre, obtenido, c.esperado); }
}
for (const [u, g] of Object.entries(casos[0].grupos)) {
  if (Motor.asignarGrupo(u) !== g) { fallos++; console.log("FALLA grupo", u); }
}
console.log(fallos ? `${fallos} fallos` : `OK: ${casos.length} casos y ${Object.keys(casos[0].grupos).length} grupos coinciden con Python`);
process.exit(fallos ? 1 : 0);
