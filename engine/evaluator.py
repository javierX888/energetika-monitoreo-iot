"""Motor de evaluación de alarmas basado en reglas configurables y patrón Registry."""

from __future__ import annotations

import json
import operator
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from engine.loader import Lectura

SEGUNDOS_POR_MINUTO = 60.0

_OPERADORES: dict[str, Callable[[Any, Any], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}


@dataclass(frozen=True)
class Alarma:
    """Representa una alarma detectada para un equipo."""

    equipo_id: str
    tipo_alarma: str
    inicio: datetime
    duracion_min: float


EvaluadorRegla = Callable[[list[Lectura], dict[str, Any]], list[Alarma]]

_REGISTRO_EVALUADORES: dict[str, EvaluadorRegla] = {}


def registrar_evaluador(
    tipo: str,
    funcion: EvaluadorRegla | None = None,
) -> Any:
    """Registra una función evaluadora para un ``tipo`` de regla.

    Puede usarse como decorador::

        @registrar_evaluador("mi_tipo")
        def evaluar_mi_tipo(lecturas_equipo, regla):
            ...

    O invocarse directamente::

        registrar_evaluador("mi_tipo", evaluar_mi_tipo)
    """

    def _decorador(fn: EvaluadorRegla) -> EvaluadorRegla:
        _REGISTRO_EVALUADORES[tipo] = fn
        return fn

    if funcion is not None:
        return _decorador(funcion)
    return _decorador


def obtener_evaluadores_registrados() -> dict[str, EvaluadorRegla]:
    """Devuelve una copia del registro actual de evaluadores por tipo."""
    return dict(_REGISTRO_EVALUADORES)


def cargar_reglas(ruta_reglas: str | Path) -> list[dict[str, Any]]:
    """Carga la lista de reglas desde un archivo JSON de configuración."""
    with open(ruta_reglas, mode="r", encoding="utf-8") as archivo:
        datos = json.load(archivo)

    if isinstance(datos, dict) and isinstance(datos.get("reglas"), list):
        return datos["reglas"]

    raise ValueError(
        "El archivo de reglas debe ser un objeto JSON con una lista en la clave 'reglas'."
    )


@registrar_evaluador("umbral_sostenido")
def _evaluar_umbral_sostenido(
    lecturas_equipo: list[Lectura],
    regla: dict[str, Any],
) -> list[Alarma]:
    """Evalúa condiciones sostenidas sobre un campo de las lecturas del equipo.

    Cálculo de ``duracion_min`` en ventanas sostenidas:
        Se agrupan lecturas consecutivas del equipo que satisfacen la condición
        ``campo <operador> umbral``. Para cada ventana contigua, ``duracion_min``
        se calcula como la diferencia en minutos entre el ``timestamp`` de la
        última lectura consecutiva que cumple la condición y el ``timestamp`` de
        la primera lectura que abrió la ventana:
        ``(ultimo_ts - inicio_ts).total_seconds() / 60``.

        De este modo no se asume un intervalo fijo de muestreo (sin números
        mágicos en código) y se mide el lapso continuo efectivamente observado
        dentro de la condición. La alarma se emite únicamente cuando
        ``duracion_min`` es estrictamente mayor que el parámetro ``duracion_min``
        definido en la regla (incluyendo ventanas que permanecen abiertas hasta
        la última lectura del equipo).
    """
    nombre = regla["nombre"]
    parametros = regla["parametros"]
    campo = parametros["campo"]
    operador_str = parametros["operador"]
    umbral = parametros["umbral"]
    duracion_umbral_min = parametros["duracion_min"]

    if operador_str not in _OPERADORES:
        raise ValueError(f"Operador no soportado en regla '{nombre}': '{operador_str}'")

    comparar = _OPERADORES[operador_str]
    alarmas: list[Alarma] = []

    inicio_ventana: datetime | None = None
    ultimo_en_ventana: datetime | None = None
    equipo_id = lecturas_equipo[0].equipo_id if lecturas_equipo else ""

    def _cerrar_ventana() -> None:
        nonlocal inicio_ventana, ultimo_en_ventana
        if inicio_ventana is None or ultimo_en_ventana is None:
            return
        # duracion_min se mide entre el primer y el último timestamp consecutivo
        # que cumplen la condición, sin asumir un intervalo fijo de muestreo.
        duracion_min = (
            ultimo_en_ventana - inicio_ventana
        ).total_seconds() / SEGUNDOS_POR_MINUTO
        if duracion_min > duracion_umbral_min:
            alarmas.append(
                Alarma(
                    equipo_id=equipo_id,
                    tipo_alarma=nombre,
                    inicio=inicio_ventana,
                    duracion_min=duracion_min,
                )
            )
        inicio_ventana = None
        ultimo_en_ventana = None

    for lectura in lecturas_equipo:
        valor = getattr(lectura, campo)
        if comparar(valor, umbral):
            if inicio_ventana is None:
                inicio_ventana = lectura.timestamp
            ultimo_en_ventana = lectura.timestamp
        else:
            _cerrar_ventana()

    _cerrar_ventana()
    return alarmas


@registrar_evaluador("brecha_reporte")
def _evaluar_brecha_reporte(
    lecturas_equipo: list[Lectura],
    regla: dict[str, Any],
) -> list[Alarma]:
    """Detecta brechas temporales entre lecturas consecutivas del mismo equipo."""
    nombre = regla["nombre"]
    brecha_max_min = regla["parametros"]["brecha_max_min"]
    alarmas: list[Alarma] = []

    for anterior, actual in zip(lecturas_equipo, lecturas_equipo[1:]):
        duracion_min = (
            actual.timestamp - anterior.timestamp
        ).total_seconds() / SEGUNDOS_POR_MINUTO
        if duracion_min > brecha_max_min:
            alarmas.append(
                Alarma(
                    equipo_id=anterior.equipo_id,
                    tipo_alarma=nombre,
                    inicio=anterior.timestamp,
                    duracion_min=duracion_min,
                )
            )

    return alarmas


def evaluar_lecturas(
    lecturas: Sequence[Lectura],
    reglas: Sequence[dict[str, Any]],
) -> list[Alarma]:
    """Evalúa todas las reglas activas sobre las lecturas agrupadas por equipo.

    Las alarmas resultantes se devuelven ordenadas por
    ``(equipo_id, inicio, tipo_alarma)``.
    """
    por_equipo: dict[str, list[Lectura]] = defaultdict(list)
    for lectura in lecturas:
        por_equipo[lectura.equipo_id].append(lectura)

    for lista_equipo in por_equipo.values():
        lista_equipo.sort(key=lambda lectura: lectura.timestamp)

    alarmas: list[Alarma] = []
    for regla in reglas:
        if not regla.get("activa", True):
            continue

        tipo = regla["tipo"]
        evaluador = _REGISTRO_EVALUADORES.get(tipo)
        if evaluador is None:
            raise ValueError(f"Tipo de regla no registrado: '{tipo}'")

        for equipo_id in sorted(por_equipo):
            alarmas.extend(evaluador(por_equipo[equipo_id], regla))

    alarmas.sort(key=lambda alarma: (alarma.equipo_id, alarma.inicio, alarma.tipo_alarma))
    return alarmas
