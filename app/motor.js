/*
 * Motor de recomendación en el navegador.
 * Replica la lógica de motor/motor_recomendacion.py para que la aplicación
 * funcione sin servidor. Las pruebas en pruebas/casos.json verifican que ambos
 * motores den el mismo resultado.
 */
(function (global) {
  "use strict";

  function fnv1a32(texto) {
    let h = 0x811c9dc5;
    for (const b of new TextEncoder().encode(String(texto))) {
      h ^= b;
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h >>> 0;
  }

  function asignarGrupo(usuario, porcentajeTratamiento = 50) {
    return fnv1a32(usuario) % 100 < porcentajeTratamiento ? "tratamiento" : "control";
  }

  function crearMotor(reglas, maxSugerencias = 3) {
    const ordenadas = reglas
      .map((r) => ({ ...r, ant: new Set(r.antecedente), cons: new Set(r.consecuente) }))
      .sort((a, b) => b.confianza - a.confianza || b.lift - a.lift || a.codigo.localeCompare(b.codigo));

    const contiene = (carrito, conjunto) => [...conjunto].every((x) => carrito.has(x));

    function recomendar(carritoIds) {
      const carrito = new Set(carritoIds.map(Number));
      const elegidas = new Map();
      for (const r of ordenadas) {
        if (!contiene(carrito, r.ant) || contiene(carrito, r.cons)) continue;
        const clave = [...r.cons].sort().join("+");
        if (elegidas.has(clave)) continue;
        elegidas.set(clave, {
          producto_id: r.consecuente[0],
          producto: r.consecuente_nombre,
          porque: r.antecedente_nombre,
          regla: r.codigo,
          confianza: r.confianza,
          lift: r.lift,
          accion: r.accion,
        });
      }
      return [...elegidas.values()]
        .sort((a, b) => b.confianza - a.confianza || b.lift - a.lift || a.regla.localeCompare(b.regla))
        .slice(0, maxSugerencias);
    }

    return { recomendar, reglas: ordenadas };
  }

  /* ---------- Simulación del piloto (proyección con tasa supuesta) ---------- */

  function mulberry32(semilla) {
    let a = semilla >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function normal(rnd) {
    let u = 0;
    while (u === 0) u = rnd();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rnd());
  }

  function gamma(rnd, forma, escala) {
    if (forma < 1) return gamma(rnd, forma + 1, escala) * Math.pow(rnd(), 1 / forma);
    const d = forma - 1 / 3, c = 1 / Math.sqrt(9 * d);
    for (;;) {
      let x, v;
      do { x = normal(rnd); v = 1 + c * x; } while (v <= 0);
      v = v * v * v;
      const u = rnd();
      if (u < 1 - 0.0331 * x ** 4 || Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v * escala;
    }
  }

  function poisson(rnd, lam) {
    if (lam > 30) return Math.max(0, Math.round(lam + Math.sqrt(lam) * normal(rnd)));
    const l = Math.exp(-lam);
    let k = 0, p = 1;
    for (;;) { p *= rnd(); if (p <= l) return k; k++; }
  }

  function canastaBase(rnd, media, desv) {
    const m = media - 1, v = desv * desv, r = (m * m) / (v - m);
    return 1 + poisson(rnd, gamma(rnd, r, m / r));
  }

  function mediaVar(xs) {
    const n = xs.length;
    let s = 0;
    for (const x of xs) s += x;
    const m = s / n;
    let q = 0;
    for (const x of xs) q += (x - m) * (x - m);
    return [m, q / (n - 1), n];
  }

  function simularPiloto(lineaBase, distribucion, tasa, pedidosPorGrupo, semilla = 42) {
    const rnd = mulberry32(semilla);
    const pk = distribucion.probabilidad_k_sugerencias;
    const { canasta_media: media, desviacion_canasta: desv, meta_canasta: meta } = lineaBase;
    const kSug = () => {
      const u = rnd();
      let acum = 0;
      for (let k = 0; k < pk.length; k++) { acum += pk[k]; if (u < acum) return k; }
      return pk.length - 1;
    };
    const control = new Array(pedidosPorGrupo), trat = new Array(pedidosPorGrupo);
    let imp = 0, acep = 0;
    for (let i = 0; i < pedidosPorGrupo; i++) control[i] = canastaBase(rnd, media, desv);
    for (let i = 0; i < pedidosPorGrupo; i++) {
      const k = kSug();
      let a = 0;
      for (let j = 0; j < k; j++) if (rnd() < tasa) a++;
      imp += k; acep += a;
      trat[i] = canastaBase(rnd, media, desv) + a;
    }
    const [mc, vc, nc] = mediaVar(control), [mt, vt, nt] = mediaVar(trat);
    const dif = mt - mc, ee = Math.sqrt(vc / nc + vt / nt);
    const efecto = distribucion.techo_productos_por_pedido * tasa;
    const ic = [dif - 1.96 * ee, dif + 1.96 * ee];
    return {
      canastaControl: mc, canastaTratamiento: mt, diferencia: dif, ic95: ic,
      impresiones: imp, aceptadas: acep, efectoEsperado: efecto,
      canastaProyectada: media + efecto, cumpleMeta: media + efecto >= meta,
      decision: ic[0] > 0 ? "ampliar" : ic[1] < 0 ? "detener" : "ajustar",
    };
  }

  function pedidosNecesarios(efecto, desv) {
    if (efecto <= 0) return Infinity;
    return Math.ceil((2 * (1.96 + 0.8416) ** 2 * desv * desv) / (efecto * efecto));
  }

  global.Motor = { fnv1a32, asignarGrupo, crearMotor, simularPiloto, pedidosNecesarios };
  if (typeof module !== "undefined") module.exports = global.Motor;
})(typeof window !== "undefined" ? window : globalThis);
