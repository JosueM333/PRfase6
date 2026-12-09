/* Canasta: aplicación del piloto de venta cruzada (Fase 6). */
(function () {
  "use strict";

  const D = window.DATOS;
  const motor = Motor.crearMotor(D.reglas);
  const porId = new Map(D.catalogo.map((p) => [p.id, p]));
  const antecedentes = new Set(D.reglas.flatMap((r) => r.antecedente));
  const LB = D.lineaBase;
  const DIST = D.distribucion;

  /* ---------- utilidades ---------- */
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n, d = 2) => new Intl.NumberFormat("es-EC", { minimumFractionDigits: d, maximumFractionDigits: d }).format(n);
  const ent = (n) => new Intl.NumberFormat("es-EC").format(Math.round(n));
  const pct = (n, d = 0) => `${num(n * 100, d)} %`;
  const signo = (n, d = 2) => (n >= 0 ? "+" : "−") + num(Math.abs(n), d);
  const icono = (id, cls = "ic") => `<svg class="${cls}" aria-hidden="true"><use href="#${id}"/></svg>`;

  const PASILLOS = {
    "fresh vegetables": "Verduras frescas", "fresh fruits": "Frutas frescas",
    "packaged vegetables fruits": "Frutas y verduras empacadas", milk: "Leche",
    "water seltzer sparkling water": "Agua y agua con gas", "packaged cheese": "Quesos empacados",
    "fresh herbs": "Hierbas frescas", "soy lactosefree": "Soya y sin lactosa", cream: "Crema",
    "packaged produce": "Productos frescos empacados", "frozen produce": "Frutas y verduras congeladas",
    eggs: "Huevos", butter: "Mantequilla", "fresh dips tapenades": "Salsas para untar", bread: "Pan",
    "packaged poultry": "Aves empacadas", "oils vinegars": "Aceites y vinagres", "lunch meat": "Embutidos",
    "canned meals beans": "Conservas y fréjoles", refrigerated: "Refrigerados", "soft drinks": "Gaseosas",
  };
  const pasillo = (p) => PASILLOS[p.pasillo] || p.pasillo;
  const iconoDep = (p) => "d-" + p.departamento.replace(/\s+/g, "-");

  /* ---------- estado ---------- */
  const estado = {
    api: false,
    usuario: "cliente-1042",
    forzar: "auto",
    carrito: new Map(),           // id -> { regla } (regla si se agregó por sugerencia)
    pedido: null,                 // { id, mostradas: Map(regla -> sugerencia) }
    contador: 0,
    sugerencias: [],
    eventos: [],
    pasillo: "todos",
    busqueda: "",
    soloReglas: false,
    contexto: "",
  };

  function grupoActual() {
    return estado.forzar === "auto" ? Motor.asignarGrupo(estado.usuario) : estado.forzar;
  }

  function nuevoPedido() {
    estado.contador += 1;
    estado.pedido = { id: "P-" + String(estado.contador).padStart(4, "0"), mostradas: new Map() };
  }
  nuevoPedido();

  /* ---------- motor: API si hay servidor, si no el del navegador ---------- */
  async function detectarApi() {
    if (!location.protocol.startsWith("http")) return;
    try {
      const r = await fetch("/api/salud", { cache: "no-store" });
      if (r.ok) {
        const j = await r.json();
        estado.api = true;
        const el = $("#estado-motor");
        el.classList.add("api");
        el.innerHTML = `${icono("i-servidor")}<span>Motor en el servidor (API, ${j.reglas} reglas)</span>`;
      }
    } catch (_) { /* sin servidor: se usa el motor local */ }
  }

  async function pedirSugerencias() {
    const carrito = [...estado.carrito.keys()];
    const grupo = grupoActual();
    if (grupo === "control" || carrito.length === 0) return [];
    if (estado.api) {
      try {
        const r = await fetch("/api/recomendar", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ usuario: estado.usuario, carrito, grupo }),
        });
        if (r.ok) return (await r.json()).sugerencias;
      } catch (_) { /* si la API falla, el checkout sigue con el motor local */ }
    }
    return motor.recomendar(carrito);
  }

  function registrar(ev) {
    const fila = {
      fecha: new Date().toISOString(), usuario: estado.usuario, grupo: grupoActual(),
      pedido_id: estado.pedido.id, tipo: ev.tipo, regla: ev.regla || "",
      producto_id: ev.producto_id ?? "", tamano_canasta: ev.tamano_canasta ?? "",
    };
    estado.eventos.push(fila);
    if (estado.api) {
      fetch("/api/evento", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(fila) }).catch(() => {});
    }
  }

  /* ================================ TIENDA ================================ */

  function renderPasillos() {
    const cuenta = new Map();
    for (const p of D.catalogo) cuenta.set(p.pasillo, (cuenta.get(p.pasillo) || 0) + 1);
    const items = [["todos", "Todos los productos", D.catalogo.length],
      ...[...cuenta].sort((a, b) => b[1] - a[1]).map(([k, n]) => [k, PASILLOS[k] || k, n])];
    $("#lista-pasillos").innerHTML = items.map(([k, nombre, n]) =>
      `<li><button type="button" data-pasillo="${esc(k)}" aria-pressed="${estado.pasillo === k}">
        <span>${esc(nombre)}</span><span class="n">${n}</span></button></li>`).join("");
  }

  function renderProductos() {
    const q = estado.busqueda.trim().toLowerCase();
    const lista = D.catalogo.filter((p) =>
      (estado.pasillo === "todos" || p.pasillo === estado.pasillo) &&
      (!estado.soloReglas || antecedentes.has(p.id)) &&
      (!q || p.nombre.toLowerCase().includes(q) || pasillo(p).toLowerCase().includes(q)));

    $("#contexto-catalogo").textContent = estado.contexto ||
      `${lista.length} de los ${D.catalogo.length} productos más comprados, ordenados por frecuencia. ` +
      "La marca amarilla indica que el producto activa una sugerencia.";

    $("#productos").innerHTML = lista.length ? lista.map((p) => {
      const en = estado.carrito.has(p.id);
      return `<li class="producto${en ? " en-carrito" : ""}">
        ${antecedentes.has(p.id) ? `<span class="activa" title="Activa una sugerencia">${icono("i-etiqueta")}</span>` : ""}
        <span class="icono-dep">${icono(iconoDep(p), "")}</span>
        <div><h3>${esc(p.nombre)}</h3><p class="pasillo">${esc(pasillo(p))}</p></div>
        <button class="agregar" type="button" data-alternar="${p.id}" aria-pressed="${en}">
          ${en ? icono("i-check") + "En el carrito" : icono("i-mas") + "Agregar"}</button>
      </li>`;
    }).join("") : `<li class="vacio-catalogo">Ningún producto coincide con “${esc(estado.busqueda)}”. Prueba con otro nombre o elige otro pasillo.</li>`;
  }

  function renderCliente() {
    const g = grupoActual();
    const auto = estado.forzar === "auto";
    $("#grupo").innerHTML = `<span class="pastilla ${g}">${g === "tratamiento" ? "Tratamiento" : "Control"}</span>` +
      `<span>${auto ? "asignado por el identificador" : "elegido a mano para la demo"}</span>`;
  }

  function renderCarrito() {
    const n = estado.carrito.size;
    $("#t-carrito").innerHTML = `${icono("i-carrito")}Carrito <span class="cuenta">${n} ${n === 1 ? "producto" : "productos"}</span>`;
    $("#lineas").innerHTML = n ? [...estado.carrito].map(([id, info]) =>
      `<li class="${info.regla ? "desde-sugerencia" : ""}"><span>${esc(porId.get(id).nombre)}</span>
        <button type="button" data-quitar="${id}" aria-label="Quitar ${esc(porId.get(id).nombre)}">${icono("i-cerrar")}</button></li>`).join("")
      : `<li class="vacio">Agrega productos del catálogo o carga un pedido real.</li>`;
    $("#pagar").disabled = n === 0;
    $("#resumen-movil").textContent = n ? `${n} ${n === 1 ? "producto" : "productos"}` : "Carrito vacío";
    $("#vaciar").hidden = n === 0;
  }

  function etiquetaHtml(s, { grande = false, tomada = false, nueva = false } = {}) {
    const combo = s.accion === "combo";
    return `<article class="etiqueta${grande ? " grande" : ""}${tomada ? " tomada" : ""}${nueva ? " nueva" : ""}">
      <p class="cifra">${num(s.confianza * 100, 0)}<small>%</small></p>
      <p class="producto-sug">${esc(s.producto)}</p>
      <p class="motivo">de los pedidos con ${esc(s.porque)} también lo llevan</p>
      <div class="pie">
        <span class="tipo">${combo ? `Combo: ${num(s.lift, 1)} veces más frecuente juntos` : "Sugerencia antes de pagar"}</span>
        <button class="tomar" type="button" data-tomar="${s.producto_id}" data-regla="${s.regla}" aria-pressed="${tomada}">
          ${tomada ? icono("i-check") + "Agregado" : icono("i-mas") + "Agregar"}</button>
      </div>
    </article>`;
  }

  async function actualizarSugerencias() {
    const g = grupoActual();
    const caja = $("#sugerencias");
    const sugs = await pedirSugerencias();
    estado.sugerencias = sugs;
    if (sugs.length) $("#resumen-movil").textContent =
      `${estado.carrito.size} ${estado.carrito.size === 1 ? "producto" : "productos"}, ${sugs.length} ${sugs.length === 1 ? "sugerencia" : "sugerencias"}`;
    if (g === "control") {
      caja.innerHTML = `<p class="control-aviso">Este cliente está en el grupo de control y no ve sugerencias. Su canasta sirve para comparar.</p>`;
      return;
    }
    if (!sugs.length) {
      caja.innerHTML = estado.carrito.size
        ? `<p class="ayuda">Ningún producto del carrito activa una regla. Prueba con uno marcado en amarillo.</p>` : "";
      return;
    }
    const nuevas = new Set();
    for (const s of sugs) {
      if (!estado.pedido.mostradas.has(s.regla)) {
        estado.pedido.mostradas.set(s.regla, s);
        nuevas.add(s.regla);
        registrar({ tipo: "impresion", regla: s.regla, producto_id: s.producto_id });
      }
    }
    caja.innerHTML = `<h3>Para completar tu canasta</h3><div class="etiquetas">${sugs.map((s) => etiquetaHtml(s, { nueva: nuevas.has(s.regla) })).join("")}</div>`;
    if (location.hash === "#piloto") renderSesion();
  }

  function refrescarTienda() {
    renderProductos();
    renderCarrito();
    renderCliente();
    actualizarSugerencias();
  }

  function alternar(id) {
    if (estado.carrito.has(id)) estado.carrito.delete(id);
    else estado.carrito.set(id, {});
    estado.contexto = "";
    refrescarTienda();
  }

  function tomar(id, regla) {
    if (estado.carrito.has(id)) estado.carrito.delete(id);
    else estado.carrito.set(id, { regla });
  }

  function cargarPedidoReal() {
    const ped = D.pedidosEjemplo[Math.floor(Math.random() * D.pedidosEjemplo.length)];
    estado.carrito = new Map(ped.map((id) => [id, {}]));
    nuevoPedido();
    estado.contexto = `Cargado un pedido real del historial con ${ped.length} productos frecuentes. ` +
      "Los productos poco frecuentes del pedido no están en este catálogo.";
    refrescarTienda();
  }

  /* ---------- pago ---------- */
  const dialogo = $("#dialogo-pago");

  function renderPago(fase) {
    const cuerpo = $("#pago-cuerpo");
    const g = grupoActual();
    const n = estado.carrito.size;
    if (fase === "sugerir") {
      const lista = estado.sugerencias;
      cuerpo.innerHTML = `
        <div><h2 id="t-pago">Antes de pagar</h2><p class="sub">Productos que suelen ir con lo que llevas.</p></div>
        <div class="etiquetas">${lista.map((s) => etiquetaHtml(s, { grande: true, tomada: estado.carrito.get(s.producto_id)?.regla === s.regla })).join("")}</div>
        <div class="pago-pie">
          <button class="boton boton-sec" type="button" data-cerrar>Volver al carrito</button>
          <button class="boton boton-pri" type="button" data-confirmar>Confirmar pedido (${n} ${n === 1 ? "producto" : "productos"})</button>
        </div>`;
    } else if (fase === "confirmar") {
      cuerpo.innerHTML = `
        <div><h2 id="t-pago">Confirmar pedido</h2>
        <p class="sub">${g === "control" ? "Cliente del grupo de control: el pago no muestra sugerencias." : "No hay sugerencias para este carrito."}</p></div>
        <dl class="resumen-pedido"><dt>Productos</dt><dd>${n}</dd><dt>Cliente</dt><dd>${esc(estado.usuario)}</dd></dl>
        <div class="pago-pie">
          <button class="boton boton-sec" type="button" data-cerrar>Volver al carrito</button>
          <button class="boton boton-pri" type="button" data-confirmar>Confirmar pedido</button>
        </div>`;
    }
  }

  function abrirPago() {
    if (!estado.carrito.size) return;
    const pendientes = grupoActual() === "tratamiento" && estado.sugerencias.length > 0;
    renderPago(pendientes ? "sugerir" : "confirmar");
    dialogo.showModal();
  }

  function confirmarPedido() {
    const pedidoId = estado.pedido.id;
    let agregados = 0;
    for (const [regla, s] of estado.pedido.mostradas) {
      const aceptada = estado.carrito.get(s.producto_id)?.regla === regla;
      if (aceptada) agregados++;
      registrar({ tipo: aceptada ? "aceptada" : "descartada", regla, producto_id: s.producto_id });
    }
    const n = estado.carrito.size;
    registrar({ tipo: "pedido", tamano_canasta: n });
    const g = grupoActual();
    $("#pago-cuerpo").innerHTML = `
      <div class="confirmado"><span class="sello">${icono("i-check")}</span>
        <div><h2 id="t-pago">Pedido confirmado</h2><p class="sub">${pedidoId} quedó en el registro del piloto${estado.api ? " y en registros/eventos.csv" : ""}.</p></div></div>
      <dl class="resumen-pedido">
        <dt>Productos</dt><dd>${n}</dd>
        <dt>Agregados por sugerencia</dt><dd>${agregados}</dd>
        <dt>Grupo</dt><dd>${g === "tratamiento" ? "Tratamiento" : "Control"}</dd>
      </dl>
      <div class="pago-pie">
        <a class="boton boton-sec" href="#piloto" data-cerrar>Ver en el registro</a>
        <button class="boton boton-pri" type="button" data-cerrar>Nuevo pedido</button>
      </div>`;
    estado.carrito = new Map();
    estado.contexto = "";
    nuevoPedido();
    refrescarTienda();
  }

  /* ================================ REGLAS ================================ */

  function renderReglas() {
    const consecuentes = new Set(D.reglas.map((r) => r.consecuente_nombre));
    $("#resumen-reglas").textContent =
      `El motor usa las ${D.reglas.length} reglas que se sostuvieron en datos nuevos durante la Fase 5. ` +
      `La regla ${D.excluidas.map((r) => `${r.antecedente_nombre} → ${r.consecuente_nombre}`).join(", ")} quedó fuera.`;
    $("#cifras-reglas").innerHTML = [
      [D.reglas.length, "reglas en uso"],
      [pct(DIST.pedidos_con_sugerencia), "de los pedidos recibe al menos una sugerencia"],
      [num(DIST.techo_productos_por_pedido), `productos extra por pedido como máximo (${signo(DIST.techo_productos_por_pedido / LB.canasta_media * 100, 1)} %)`],
      [consecuentes.size, "productos distintos se recomiendan"],
    ].map(([v, t]) => `<div><strong>${v}</strong><span>${t}</span></div>`).join("");

    const fila = (r, excluida) => `<tr class="${excluida ? "excluida" : ""}">
      <th scope="row" class="codigo">${r.codigo}</th>
      <td class="prod">${esc(r.antecedente_nombre)}</td>
      <td class="flecha">${icono("i-flecha")}</td>
      <td class="prod">${esc(r.consecuente_nombre)}</td>
      <td><span class="barra-conf"><span class="riel"><span class="lleno" style="width:${(r.confianza / 0.4 * 100).toFixed(1)}%"></span></span><b>${pct(r.confianza, 1)}</b></span></td>
      <td class="num">${num(r.lift)}</td>
      <td class="num${r.lift_train <= 1.5 ? " bajo" : ""}">${num(r.lift_train)}</td>
      <td class="num">${excluida ? "–" : num(r.mostradas_por_1000, 1)}</td>
      <td>${excluida ? `<span class="motivo-ex">Excluida. ${esc(r.motivo)}</span>`
        : r.accion === "combo" ? `<span class="formato combo">${icono("i-etiqueta")}Combo promocional</span>`
          : `<span class="formato">Sugerencia antes de pagar</span>`}</td>
    </tr>`;
    $("#filas-reglas").innerHTML = D.reglas.map((r) => fila(r, false)).join("") + D.excluidas.map((r) => fila(r, true)).join("");
    $("#nota-reglas").textContent =
      "Confianza y lift recalculados sobre los 3,2 millones de pedidos del historial. La barra de confianza llega hasta 40 %. " +
      "“Se muestra” cuenta las veces que la regla es la elegida para su producto: si dos reglas recomiendan lo mismo, se muestra la de mayor confianza. " +
      "Formato: combo promocional si el lift es 2 o más; si no, sugerencia antes de pagar.";
  }

  /* ================================ PILOTO ================================ */

  function renderEje(tasa) {
    const angosto = $("#eje-canasta").getBoundingClientRect().width < 600;
    const W = angosto ? 420 : 720;
    $("#eje-canasta").setAttribute("viewBox", `0 0 ${W} 150`);
    const min = 10.0, max = 10.7, x0 = 24, x1 = W - 24, y = 82;
    const X = (v) => x0 + ((v - min) / (max - min)) * (x1 - x0);
    const proy = LB.canasta_media + DIST.techo_productos_por_pedido * tasa;
    const techo = LB.canasta_media + DIST.techo_productos_por_pedido;
    let s = `<desc id="eje-desc">Canasta actual ${num(LB.canasta_media)}, proyección ${num(proy)}, techo ${num(techo)}, meta ${num(LB.meta_canasta)} productos por pedido.</desc>`;
    s += `<line x1="${x0}" x2="${x1}" y1="${y}" y2="${y}" stroke="#d3dbcf" stroke-width="6" stroke-linecap="round"/>`;
    s += `<line x1="${X(LB.canasta_media)}" x2="${X(proy)}" y1="${y}" y2="${y}" stroke="#ffd13b" stroke-width="6"/>`;
    s += `<line x1="${X(proy)}" x2="${X(LB.meta_canasta)}" y1="${y}" y2="${y}" stroke="#a8204b" stroke-width="1.5" stroke-dasharray="3 4"/>`;
    for (let v = 10.0; v <= 10.7001; v += 0.1) {
      s += `<line x1="${X(v)}" x2="${X(v)}" y1="${y + 6}" y2="${y + 11}" stroke="#4b6154"/>`;
      s += `<text x="${X(v)}" y="${y + 26}" text-anchor="middle" font-size="12" fill="#4b6154">${num(v, 1)}</text>`;
    }
    const marca = (v, txt, valor, fuerte) =>
      `<line x1="${X(v)}" x2="${X(v)}" y1="${y - 26}" y2="${y + 6}" stroke="#1e3a2b" stroke-width="${fuerte ? 2.5 : 1.5}" ${fuerte ? "" : 'stroke-dasharray="4 3"'}/>` +
      `<text x="${X(v)}" y="${y - 44}" text-anchor="middle" font-size="12" fill="#4b6154">${txt}</text>` +
      `<text x="${X(v)}" y="${y - 30}" text-anchor="middle" font-size="14" font-weight="700" fill="#1e3a2b">${valor}</text>`;
    s += marca(LB.canasta_media, "Hoy", num(LB.canasta_media), true);
    s += marca(techo, angosto ? "Techo" : "Techo con 100 % de aceptación", num(techo), false);
    s += marca(LB.meta_canasta, "Meta +5 %", num(LB.meta_canasta), true);
    // marcador de la proyección con forma de etiqueta
    const px = X(proy);
    s += `<g transform="translate(${px} ${y})"><path d="M0 -9 L9 0 L0 9 L-9 0Z" fill="#ffd13b" stroke="#1e3a2b" stroke-width="1.5"/></g>`;
    const etiq = angosto ? `Proyección: ${num(proy)}` : `Proyección con ${pct(tasa)} de aceptación: ${num(proy)}`;
    const mitad = angosto ? 60 : 160;
    s += `<text x="${Math.min(Math.max(px, x0 + mitad), x1 - mitad)}" y="${y + 50}" text-anchor="middle" font-size="13" font-weight="700" fill="#1e3a2b">${etiq}</text>`;
    $("#eje-canasta").innerHTML = s;
  }

  function simular() {
    const tasa = Number($("#tasa").value) / 100;
    const n = Number(new FormData($("#form-simulacion")).get("n"));
    const r = Motor.simularPiloto(LB, DIST, tasa, n, 42);
    const necesarios = Motor.pedidosNecesarios(r.efectoEsperado, LB.desviacion_canasta);
    renderEje(tasa);
    $("#tablero").innerHTML = `
      <div class="control"><dt>Control</dt><dd>${num(r.canastaControl)}<small>productos por pedido</small></dd></div>
      <div class="tratamiento"><dt>Tratamiento</dt><dd>${num(r.canastaTratamiento)}<small>${ent(r.aceptadas)} sugerencias aceptadas de ${ent(r.impresiones)}</small></dd></div>
      <div><dt>Diferencia</dt><dd>${signo(r.diferencia)}<small>IC 95 %: ${signo(r.ic95[0])} a ${signo(r.ic95[1])}</small></dd></div>
      <div><dt>Pedidos necesarios por grupo</dt><dd>${ent(necesarios)}<small>para detectar ${signo(r.efectoEsperado, 3)} productos con 80 % de potencia</small></dd></div>`;
    const decision = {
      ampliar: `<strong>Decisión según el plan: ampliar.</strong> Con ${ent(n)} pedidos por grupo, el aumento de la canasta se distingue de 0.`,
      ajustar: `<strong>Decisión según el plan: ajustar o extender.</strong> Con ${ent(n)} pedidos por grupo, la diferencia no se distingue de 0. Por eso el piloto usa la tasa de aceptación como indicador principal: se mide en cada sugerencia y necesita muchos menos pedidos.`,
      detener: `<strong>Decisión según el plan: detener.</strong> La canasta del grupo tratamiento queda por debajo de la de control.`,
    }[r.decision];
    const meta = r.cumpleMeta
      ? " La canasta proyectada alcanza la meta."
      : ` En cualquier caso, la canasta proyectada (${num(r.canastaProyectada)}) no llega a la meta de ${num(LB.meta_canasta)}: las 9 reglas no bastan ni con 100 % de aceptación.`;
    $("#veredicto").innerHTML = decision + meta;
  }

  function renderSesion() {
    const ev = estado.eventos;
    const caja = $("#sesion-cuerpo");
    $("#descargar").hidden = ev.length === 0;
    if (!ev.length) {
      caja.innerHTML = `<div class="vacio-sesion"><p>Aún no hay eventos. Cada pedido que hagas en la tienda aparece aquí con sus sugerencias.</p>
        <a class="boton boton-pri" href="#tienda">Ir a la tienda</a></div>`;
      return;
    }
    const pedidos = { control: [], tratamiento: [] };
    let imp = 0, acep = 0;
    for (const e of ev) {
      if (e.tipo === "pedido") pedidos[e.grupo].push(Number(e.tamano_canasta));
      if (e.tipo === "impresion") imp++;
      if (e.tipo === "aceptada") acep++;
    }
    const pedidosTxt = (xs) => `${xs.length} ${xs.length === 1 ? "pedido" : "pedidos"}`;
    const media = (xs) => (xs.length ? num(xs.reduce((a, b) => a + b, 0) / xs.length) : "–");
    const nombres = { impresion: "Sugerencia mostrada", aceptada: "Sugerencia aceptada", descartada: "Sugerencia descartada", pedido: "Pedido confirmado" };
    caja.innerHTML = `
      <dl class="tablero sesion-tab">
        <div class="control"><dt>Canasta media, control</dt><dd>${media(pedidos.control)}<small>${pedidosTxt(pedidos.control)}</small></dd></div>
        <div class="tratamiento"><dt>Canasta media, tratamiento</dt><dd>${media(pedidos.tratamiento)}<small>${pedidosTxt(pedidos.tratamiento)}</small></dd></div>
        <div><dt>Sugerencias mostradas</dt><dd>${imp}</dd></div>
        <div><dt>Aceptadas</dt><dd>${acep}</dd></div>
        <div><dt>Tasa de aceptación</dt><dd>${imp ? pct(acep / imp) : "–"}<small>las pendientes se cuentan al confirmar</small></dd></div>
      </dl>
      <div class="tabla-envoltura"><table>
        <thead><tr><th scope="col">Hora</th><th scope="col">Pedido</th><th scope="col">Cliente</th><th scope="col">Grupo</th><th scope="col">Evento</th><th scope="col">Regla</th><th scope="col">Producto</th><th scope="col" class="num">Productos</th></tr></thead>
        <tbody>${ev.slice(-15).reverse().map((e) => `<tr>
          <td>${new Date(e.fecha).toLocaleTimeString("es-EC")}</td><td>${e.pedido_id}</td><td>${esc(e.usuario)}</td>
          <td><span class="pastilla ${e.grupo}">${e.grupo === "tratamiento" ? "Tratamiento" : "Control"}</span></td>
          <td class="tipo-ev ${e.tipo}">${nombres[e.tipo]}</td><td>${e.regla}</td>
          <td>${e.producto_id !== "" ? esc(porId.get(Number(e.producto_id))?.nombre || e.producto_id) : ""}</td>
          <td class="num">${e.tamano_canasta}</td></tr>`).join("")}</tbody>
      </table></div>
      <p class="nota">${ev.length > 15 ? `Se muestran los últimos 15 de ${ev.length} eventos.` : `${ev.length} ${ev.length === 1 ? "evento" : "eventos"} en esta sesión.`}${estado.api ? " El servidor también los guarda en registros/eventos.csv." : " Abre la app con servidor.py para guardarlos en registros/eventos.csv."}</p>`;
  }

  function descargarCsv() {
    const campos = ["fecha", "usuario", "grupo", "pedido_id", "tipo", "regla", "producto_id", "tamano_canasta"];
    const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const csv = [campos.join(","), ...estado.eventos.map((e) => campos.map((c) => q(e[c])).join(","))].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "eventos_piloto.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  /* ================================ NAVEGACIÓN ================================ */

  const TITULOS = { tienda: "Tienda", reglas: "Reglas en uso", piloto: "Piloto A/B", plan: "Plan de despliegue" };
  let simulado = false;
  function mostrar() {
    const id = (location.hash || "#tienda").slice(1);
    const destino = TITULOS[id] ? id : "tienda";
    for (const s of document.querySelectorAll(".pantalla")) s.hidden = s.id !== "pantalla-" + destino;
    for (const a of document.querySelectorAll(".pestanas a")) {
      if (a.dataset.pantalla === destino) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    document.title = `${TITULOS[destino]} | Canasta`;
    if (destino === "piloto") {
      if (!simulado) { simular(); simulado = true; }
      renderSesion();
    }
    window.scrollTo(0, 0);
  }

  /* ---------- eventos ---------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button, a");
    if (!b) return;
    if (b.dataset.pasillo) { estado.pasillo = b.dataset.pasillo; renderPasillos(); renderProductos(); }
    else if (b.dataset.alternar) alternar(Number(b.dataset.alternar));
    else if (b.dataset.quitar) alternar(Number(b.dataset.quitar));
    else if (b.dataset.tomar) {
      tomar(Number(b.dataset.tomar), b.dataset.regla);
      if (dialogo.open) { renderPago("sugerir"); renderCarrito(); renderProductos(); }
      else refrescarTienda();
    }
    else if (b.hasAttribute("data-confirmar")) confirmarPedido();
    else if (b.hasAttribute("data-cerrar")) dialogo.close();
  });
  dialogo.addEventListener("close", () => refrescarTienda());
  $("#pagar").addEventListener("click", abrirPago);
  $("#ir-carrito").addEventListener("click", () => $(".carrito").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));
  $("#vaciar").addEventListener("click", () => { estado.carrito = new Map(); estado.contexto = ""; refrescarTienda(); });
  $("#cargar-pedido").addEventListener("click", cargarPedidoReal);
  $("#buscar").addEventListener("input", (e) => { estado.busqueda = e.target.value; renderProductos(); });
  $("#solo-reglas").addEventListener("change", (e) => { estado.soloReglas = e.target.checked; renderProductos(); });
  $("#usuario").addEventListener("change", (e) => {
    estado.usuario = e.target.value.trim() || "cliente-1042";
    e.target.value = estado.usuario;
    nuevoPedido();
    refrescarTienda();
  });
  for (const r of document.querySelectorAll('input[name="forzar"]')) {
    r.addEventListener("change", () => { estado.forzar = r.value; nuevoPedido(); refrescarTienda(); });
  }
  $("#tasa").addEventListener("input", (e) => { $("#tasa-valor").textContent = `${e.target.value} %`; renderEje(e.target.value / 100); });
  $("#form-simulacion").addEventListener("submit", (e) => { e.preventDefault(); simular(); });
  $("#descargar").addEventListener("click", descargarCsv);
  window.addEventListener("hashchange", mostrar);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([e]) => { $("#ir-carrito").hidden = e.isIntersecting; }).observe($(".carrito"));
  }

  /* ---------- inicio ---------- */
  $("#ref-cobertura").textContent = pct(DIST.pedidos_con_sugerencia);
  renderPasillos();
  renderReglas();
  refrescarTienda();
  mostrar();
  detectarApi();
})();
