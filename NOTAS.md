# Notas de desarrollo — Energetika Monitoreo IoT

## Decisiones técnicas
- **Carga de datos sin dependencias externas:** `engine/loader.py` lee el CSV con librería estándar de Python, ordena por equipo y hora, y valida/limpia las temperaturas.
- **Reglas configurables y extensibles:** Los umbrales y tiempos viven en `config/rules.json` (sin valores fijos en el código) y `engine/evaluator.py` usa un registro por tipo de regla para agregar nuevas alarmas fácilmente.
- **Un solo motor para todo:** Tanto la consola (`detector.py`) como la API web (`app.py` con FastAPI y dashboard en HTML/Chart.js) reutilizan exactamente la misma lógica de `engine/`.

## Prompts reales utilizados en Antigravity
1. **Prompt 1 — Capa de ingesta y tests:**
   > Contexto: Vamos a construir la capa de ingesta para `data/lecturas_24h.csv` (`timestamp, equipo_id, temperatura_c, estado`). Al revisar los datos detecté filas con `temperatura_c` corrupta en formato fecha `YYYY-MM-DD` (ej. `2026-08-09`, por conversión de Excel en español); descartarlas rompería la continuidad de las alarmas.
   > Tarea: Crear `engine/loader.py` usando solo librería estándar (`csv`, `datetime`) para leer el CSV, ordenar por `equipo_id` y `timestamp`, y normalizar `temperatura_c` a `float`. Implementar `parse_temperatura(valor)` para reconstruir `YYYY-MM-DD` a `float(f"{dia}.{mes}")`, llevar un contador de filas sanitizadas y omitir solo valores irrecuperables. Agregar tests con `pytest` en `tests/test_loader.py` cubriendo: float normal, fecha corrupta, valor inválido y orden temporal.
   > Alcance: solo ingesta y tests; no implementar aún el motor de alarmas ni el frontend.

2. **Prompt 2 — Motor de reglas y CLI:**
   > Contexto: `engine/loader.py` ya entrega `ResultadoCarga` con `Lectura(timestamp, equipo_id, temperatura_c, estado)` ordenadas por `(equipo_id, timestamp)`. Ahora debemos crear el motor de alarmas y la CLI (`detector.py`).
   > Tarea: Crear `config/rules.json` (sin números mágicos en código) con dos reglas: 1) `temperatura_alta_sostenida`: `temperatura_c > 8` por más de 30 minutos continuos; 2) `equipo_sin_reporte`: diferencia entre lecturas consecutivas del mismo equipo mayor a 15 minutos. Crear `engine/evaluator.py` usando un patrón Registry por `tipo` de regla (`umbral_sostenido` y `brecha_reporte`), permitiendo añadir reglas del mismo tipo solo editando `rules.json` y tipos nuevos registrando funciones evaluadoras. Documentar en comentario cómo se calcula `duracion_min` en ventanas sostenidas. Crear `detector.py` que cargue `config/rules.json` y `data/lecturas_24h.csv` (reutilizando `engine/loader.py`) e imprima una línea por alarma con el formato: `equipo_id | tipo_alarma | inicio | duracion_min`. Crear `tests/test_evaluator.py` probando casos borde (30 vs 35 min, brecha 15 vs 20 min, regla extra en JSON e integración con `lecturas_24h.csv`).
   > Alcance: solo reglas, motor, CLI y tests; aún no crear FastAPI ni dashboard.

3. **Prompt 3 — API FastAPI y dashboard web:**
   > Contexto: Con la base de `engine/` y `config/rules.json` ya funcionando sobre `data/lecturas_24h.csv`, vamos a crear la API web con FastAPI y el dashboard HTML reutilizando `engine/` sin duplicar lógica.
   > Tarea: Crear `app.py` con FastAPI: `GET /` (sirve `static/index.html`), `GET /api/equipos` (último estado conocido de cada equipo e indicador de alarmas), `GET /api/lecturas/{equipo_id}?horas=2` (lecturas de las últimas `horas` respecto al último timestamp disponible) y `GET /api/alarmas` (alarmas detectadas usando `config/rules.json`). Crear `static/index.html` autocontenido (Tailwind CDN + Chart.js CDN) con tabla del último estado de los 5 equipos, selector de equipo y gráfico de líneas de temperatura de las últimas 2 horas (con línea de umbral en 8 °C) y lista de alarmas detectadas.
   > Alcance: backend FastAPI mínimo y dashboard `static/index.html` ejecutables con `uvicorn app:app --reload`.

## Qué fue más difícil o hizo repensar
- **Protección contra corrupción de Excel:** Al abrir el CSV en planilla se convirtieron decimales en fechas (`2026-08-09` en vez de `9.8`). Se decidió reconstruir esos valores automáticamente al cargar para no perder lecturas ni ocultar fallas.
- **Duración real de las alarmas y casos límite:** Calcular la duración usando las horas reales de cada lectura (en vez de asumir reportes exactos cada 5 min) y validar los bordes precisos (30 vs 35 min, brechas de 15 vs 20 min y alertas activas al final del día).

## Tiempo real invertido
- **Tiempo efectivo:** ~3.5 a 4 horas (ingesta y tests, motor de alarmas/CLI, API/dashboard y documentación).