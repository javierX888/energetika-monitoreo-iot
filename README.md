# Monitoreo IoT y Detección de Alarmas — Energetika

Sistema en Python para ingestar y sanitizar lecturas de sensores desde CSV, evaluar reglas configurables de alarmas y exponer los resultados por CLI y API/dashboard web con FastAPI.

## Instalación y ejecución de tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -v
```

## Uso de la CLI y la API web

```bash
# Ejecutar detector de alarmas por consola
.venv/bin/python detector.py

# Levantar API FastAPI y dashboard web en http://127.0.0.1:8000
.venv/bin/uvicorn app:app --reload
```