"""Capa de ingesta y sanitización de lecturas IoT desde CSV."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Lectura:
    """Representa una lectura normalizada de temperatura de un equipo."""

    timestamp: datetime
    equipo_id: str
    temperatura_c: float
    estado: str


@dataclass(frozen=True)
class ResultadoCarga:
    """Resultado de la ingesta del archivo CSV con métricas de sanitización."""

    lecturas: list[Lectura]
    filas_sanitizadas: int
    filas_omitidas: int


def parse_temperatura(valor: str | None) -> tuple[float | None, bool]:
    """Normaliza ``temperatura_c`` a ``float``.

    Intenta primero la conversión directa a ``float``. Si falla, detecta el
    formato de fecha ``YYYY-MM-DD`` producto de la conversión automática de
    Excel en español (ej. ``2026-08-09`` -> ``9.8``) y lo reconstruye como
    ``float(f"{dia}.{mes}")``.

    Returns:
        Una tupla ``(temperatura, sanitizada)`` donde ``temperatura`` es
        ``None`` si el valor es irrecuperable y ``sanitizada`` indica si se
        aplicó la reconstrucción desde fecha.
    """
    if valor is None:
        return None, False

    texto = valor.strip()
    if not texto:
        return None, False

    try:
        temperatura = float(texto)
    except ValueError:
        temperatura = None

    if temperatura is not None:
        if math.isfinite(temperatura):
            return temperatura, False
        return None, False

    if len(texto) == 10:
        try:
            fecha = datetime.strptime(texto, "%Y-%m-%d")
        except ValueError:
            return None, False
        return float(f"{fecha.day}.{fecha.month}"), True

    return None, False


def cargar_lecturas(ruta_csv: str | Path) -> ResultadoCarga:
    """Lee un CSV de lecturas IoT, sanitiza temperaturas y ordena los registros.

    Las filas se ordenan por ``equipo_id`` y ``timestamp`` ascendente. Solo se
    omiten filas con campos esenciales ausentes o valores irrecuperables.
    """
    lecturas: list[Lectura] = []
    filas_sanitizadas = 0
    filas_omitidas = 0

    with open(ruta_csv, mode="r", encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        for fila in lector:
            raw_ts = (fila.get("timestamp") or "").strip()
            equipo_id = (fila.get("equipo_id") or "").strip()
            estado = (fila.get("estado") or "").strip().lower()

            if not raw_ts or not equipo_id:
                filas_omitidas += 1
                continue

            try:
                timestamp = datetime.fromisoformat(raw_ts)
            except ValueError:
                filas_omitidas += 1
                continue

            temperatura, sanitizada = parse_temperatura(fila.get("temperatura_c"))
            if temperatura is None:
                filas_omitidas += 1
                continue

            if sanitizada:
                filas_sanitizadas += 1

            lecturas.append(
                Lectura(
                    timestamp=timestamp,
                    equipo_id=equipo_id,
                    temperatura_c=temperatura,
                    estado=estado,
                )
            )

    lecturas.sort(key=lambda lectura: (lectura.equipo_id, lectura.timestamp))

    return ResultadoCarga(
        lecturas=lecturas,
        filas_sanitizadas=filas_sanitizadas,
        filas_omitidas=filas_omitidas,
    )
