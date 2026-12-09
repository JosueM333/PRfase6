# Fase 6: Despliegue del motor de venta cruzada

Proyecto CRISP-DM con el dataset público de Instacart Market Basket Analysis.

Esta carpeta pone en producción las **9 reglas de asociación estables** de la Fase 5 como un
motor de recomendación que sugiere productos antes de pagar. Lo hace como **piloto A/B**, porque
la Fase 5 mostró que estas reglas pueden subir la canasta como máximo un +3,0 %, por debajo de la
meta de +5 %.

## Cómo abrirlo

**Opción A: Streamlit (para desplegar en Streamlit Community Cloud).**

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Para publicarla en [share.streamlit.io](https://share.streamlit.io): *Create app* → elegir este
repositorio, rama `main` y **Main file path: `streamlit_app.py`**. Streamlit Cloud instala
`requirements.txt` y toma el tema de `.streamlit/config.toml`. En esta versión el motor corre en
Python dentro de la app y los eventos del piloto quedan en la sesión; se descargan en CSV desde la
pestaña Piloto A/B (el disco de Streamlit Cloud no es persistente).

**Opción 1: con servidor propio.** Solo necesita Python 3.9 o superior, sin instalar nada.

```bash
python servidor.py
```

Se abre `http://localhost:8000`. El motor corre en Python, la app lo consulta por API y los eventos
del piloto se guardan en `registros/eventos.csv`.

**Opción 2: sin servidor.** Doble clic en `app/index.html`. El motor corre en el navegador (misma
lógica) y los eventos quedan en la sesión; se pueden descargar en CSV desde la pantalla Piloto A/B.

## Pantallas

| Pantalla | Para qué sirve |
|---|---|
| Tienda | Simula el checkout. Se arma un carrito (o se carga un pedido real del historial) y el motor muestra las sugerencias como etiquetas de góndola. El cliente cae en el grupo tratamiento o control según su identificador. |
| Reglas | Las 9 reglas en uso con confianza, lift, lift en `train`, frecuencia con que se muestran y formato (combo o sugerencia). Incluye la regla excluida y el motivo. |
| Piloto A/B | Simula el piloto con una tasa de aceptación supuesta y muestra la canasta proyectada frente a la meta. Debajo, el registro de los pedidos hechos en la Tienda. |
| Plan de despliegue | Etapas, indicadores de monitoreo, criterios de decisión, mantenimiento y riesgos. |

## Estructura

```
instacart-fase6-despliegue/
├── streamlit_app.py          app de Streamlit (archivo principal para Streamlit Cloud)
├── .streamlit/config.toml    tema de la app de Streamlit
├── requirements.txt          dependencias de la app de Streamlit
├── requirements-datos.txt    dependencias de preparar_datos.py
├── servidor.py               API + app web (biblioteca estándar)
├── preparar_datos.py         genera datos/ a partir de las salidas de Colab
├── motor/
│   ├── motor_recomendacion.py   motor de reglas y asignación A/B
│   └── piloto.py                registro de eventos, métricas, simulación y decisión
├── datos/
│   ├── reglas_estables.csv / .json   las 9 reglas que usa el motor
│   ├── regla_excluida.json           Organic Whole Milk → Banana y el motivo
│   ├── catalogo.json                 102 productos frecuentes
│   ├── linea_base.json               canasta media 10,09 y meta 10,59
│   ├── distribucion_sugerencias.json sugerencias por pedido en los 3,2 M pedidos
│   └── pedidos_ejemplo.json          200 pedidos reales para la demo
├── app/                      index.html, estilos.css, motor.js, app.js, datos.js, fuentes/
├── pruebas/                  pruebas del motor (Python) y verificación del motor JS
└── registros/                eventos.csv del piloto (se crea al usar el servidor)
```

## Cómo decide el motor

1. Una regla A → B se activa si el carrito tiene A y todavía no tiene B.
2. Si varias reglas recomiendan el mismo producto, se muestra la de mayor confianza.
3. Se muestran hasta 3 sugerencias, ordenadas por confianza.
4. Lift ≥ 2 se presenta como combo promocional; el resto, como sugerencia antes de pagar.
5. El grupo A/B sale de un hash FNV-1a del identificador del cliente: el mismo cliente siempre cae
   en el mismo grupo. El grupo control no ve sugerencias.

Confianza y lift son los recalculados en la Fase 5 sobre los 3.214.874 pedidos `prior`.

## API

```
GET  /api/salud
GET  /api/reglas
POST /api/recomendar   {"usuario": "cliente-1042", "carrito": [27966, 47209]}
POST /api/evento       {"usuario": "...", "grupo": "tratamiento", "tipo": "aceptada", "regla": "R1", "producto_id": 21137}
GET  /api/metricas
```

Tipos de evento: `impresion`, `aceptada`, `descartada`, `pedido` (con `tamano_canasta`).

## Pruebas

```bash
python -m unittest discover pruebas -v     # 14 pruebas del motor y del piloto
node pruebas/verificar_motor_js.js         # el motor JS da lo mismo que el de Python
python -m motor.piloto                     # tabla de simulación y pedidos necesarios
```

## Volver a generar los datos

Después de correr el notebook en Colab, descargar la carpeta con sus salidas
(`reglas_escenario_A.csv`, `evaluacion_fase5.csv`, `productos_frecuentes.csv`, `linea_base.csv`,
`matriz_transacciones.npz`) y ejecutar:

```bash
pip install -r requirements-datos.txt
python preparar_datos.py --entrada ruta/a/Creados
```

Es el mismo paso que el plan prevé cada mes para recalcular las reglas.

## Resultados clave para el informe

- **9 reglas en uso**; *Organic Whole Milk → Banana* queda fuera (lift en `train` 1,490 < 1,5).
- **26,2 %** de los pedidos recibe al menos una sugerencia.
- Techo con las 9 reglas: **0,307 productos por pedido** (+3,04 %). La canasta llegaría como máximo
  a 10,40, por debajo de la meta de 10,59.
- Para detectar el efecto en la canasta con una aceptación del 10 % se necesitan unos **943.000
  pedidos por grupo**. Por eso la tasa de aceptación es el indicador principal del piloto.

Fuente tipográfica: Archivo (SIL Open Font License), incluida en `app/fuentes/`.
