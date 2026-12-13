"""API web FastAPI para monitoreo IoT reutilizando el motor en engine/."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from engine.evaluator import Alarma, cargar_reglas, evaluar_lecturas
from engine.loader import Lectura, cargar_lecturas

BASE_DIR = Path(__file__).resolve().parent
RUTA_CSV_DEFAULT = BASE_DIR / "data" / "lecturas_24h.csv"
RUTA_REGLAS_DEFAULT = BASE_DIR / "config" / "rules.json"
RUTA_INDEX_HTML = BASE_DIR / "static" / "index.html"


def _formatear_ts(lectura_o_alarma_ts: Any) -> str:
    return lectura_o_alarma_ts.strftime("%Y-%m-%d %H:%M:%S")


def _obtener_umbral_temperatura(reglas: list[dict[str, Any]]) -> float | None:
    """Extrae el umbral de temperatura desde rules.json sin duplicar constantes."""
    for regla in reglas:
        if not regla.get("activa", True):
            continue
        params = regla.get("parametros", {})
        if (
            regla.get("tipo") == "umbral_sostenido"
            and params.get("campo") == "temperatura_c"
            and "umbral" in params
        ):
            return float(params["umbral"])
    return None


class _EstadoDatos:
    """Cache ligera en memoria invalidada automáticamente si cambian CSV o JSON."""

    def __init__(self, ruta_csv: Path, ruta_reglas: Path) -> None:
        self.ruta_csv = ruta_csv
        self.ruta_reglas = ruta_reglas
        self._firma: tuple[float, float] | None = None
        self._lecturas_por_equipo: dict[str, list[Lectura]] = {}
        self._reglas: list[dict[str, Any]] = []
        self._alarmas: list[Alarma] = []
        self._filas_sanitizadas: int = 0

    def _refrescar_si_cambio(self) -> None:
        firma_actual = (
            self.ruta_csv.stat().st_mtime,
            self.ruta_reglas.stat().st_mtime,
        )
        if firma_actual == self._firma:
            return

        resultado = cargar_lecturas(self.ruta_csv)
        reglas = cargar_reglas(self.ruta_reglas)
        alarmas = evaluar_lecturas(resultado.lecturas, reglas)

        por_equipo: dict[str, list[Lectura]] = defaultdict(list)
        for lectura in resultado.lecturas:
            por_equipo[lectura.equipo_id].append(lectura)

        self._lecturas_por_equipo = dict(sorted(por_equipo.items()))
        self._reglas = reglas
        self._alarmas = alarmas
        self._filas_sanitizadas = resultado.filas_sanitizadas
        self._firma = firma_actual

    @property
    def lecturas_por_equipo(self) -> dict[str, list[Lectura]]:
        self._refrescar_si_cambio()
        return self._lecturas_por_equipo

    @property
    def reglas(self) -> list[dict[str, Any]]:
        self._refrescar_si_cambio()
        return self._reglas

    @property
    def alarmas(self) -> list[Alarma]:
        self._refrescar_si_cambio()
        return self._alarmas


def crear_app(
    ruta_csv: Path = RUTA_CSV_DEFAULT,
    ruta_reglas: Path = RUTA_REGLAS_DEFAULT,
    ruta_index: Path = RUTA_INDEX_HTML,
) -> FastAPI:
    """Construye la aplicación FastAPI conectada a los archivos de datos y reglas."""
    estado = _EstadoDatos(ruta_csv=ruta_csv, ruta_reglas=ruta_reglas)

    api = FastAPI(
        title="Energetika Monitoreo IoT",
        description="API y dashboard de monitoreo de temperatura y alarmas IoT.",
    )

    @api.get("/", include_in_schema=False)
    def servir_dashboard() -> FileResponse:
        if not ruta_index.exists():
            raise HTTPException(status_code=404, detail="Dashboard no encontrado")
        return FileResponse(ruta_index, media_type="text/html; charset=utf-8")

    @api.get("/api/equipos")
    def listar_equipos() -> list[dict[str, Any]]:
        alarmas_por_equipo: dict[str, list[Alarma]] = defaultdict(list)
        for alarma in estado.alarmas:
            alarmas_por_equipo[alarma.equipo_id].append(alarma)

        equipos: list[dict[str, Any]] = []
        for equipo_id, lecturas in estado.lecturas_por_equipo.items():
            ultima = lecturas[-1]
            alarmas_eq = alarmas_por_equipo.get(equipo_id, [])
            equipos.append(
                {
                    "equipo_id": equipo_id,
                    "temperatura_c": ultima.temperatura_c,
                    "estado": ultima.estado,
                    "timestamp": _formatear_ts(ultima.timestamp),
                    "tiene_alarma": len(alarmas_eq) > 0,
                    "total_alarmas": len(alarmas_eq),
                    "tipos_alarma": sorted({a.tipo_alarma for a in alarmas_eq}),
                }
            )
        return equipos

    @api.get("/api/lecturas/{equipo_id}")
    def obtener_lecturas_equipo(
        equipo_id: str,
        horas: float = Query(default=2.0, gt=0, le=168),
    ) -> dict[str, Any]:
        lecturas_equipo = estado.lecturas_por_equipo.get(equipo_id)
        if not lecturas_equipo:
            raise HTTPException(
                status_code=404,
                detail=f"Equipo '{equipo_id}' no encontrado",
            )

        ultimo_ts = lecturas_equipo[-1].timestamp
        inicio_ventana = ultimo_ts - timedelta(hours=horas)
        recientes = [
            {
                "timestamp": _formatear_ts(lectura.timestamp),
                "temperatura_c": lectura.temperatura_c,
                "estado": lectura.estado,
            }
            for lectura in lecturas_equipo
            if lectura.timestamp >= inicio_ventana
        ]

        return {
            "equipo_id": equipo_id,
            "horas": horas,
            "umbral_temperatura_c": _obtener_umbral_temperatura(estado.reglas),
            "lecturas": recientes,
        }

    @api.get("/api/alarmas")
    def listar_alarmas() -> list[dict[str, Any]]:
        return [
            {
                "equipo_id": alarma.equipo_id,
                "tipo_alarma": alarma.tipo_alarma,
                "inicio": _formatear_ts(alarma.inicio),
                "duracion_min": (
                    int(alarma.duracion_min)
                    if alarma.duracion_min.is_integer()
                    else round(alarma.duracion_min, 2)
                ),
            }
            for alarma in estado.alarmas
        ]

    return api


app = crear_app()
