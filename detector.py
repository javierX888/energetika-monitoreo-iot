"""CLI para detectar alarmas a partir de lecturas IoT y reglas configurables."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from engine.evaluator import Alarma, cargar_reglas, evaluar_lecturas
from engine.loader import cargar_lecturas

BASE_DIR = Path(__file__).resolve().parent
RUTA_CSV_DEFAULT = BASE_DIR / "data" / "lecturas_24h.csv"
RUTA_REGLAS_DEFAULT = BASE_DIR / "config" / "rules.json"


def formatear_duracion(duracion_min: float) -> str:
    """Formatea minutos evitando decimales innecesarios en valores enteros."""
    if duracion_min.is_integer():
        return str(int(duracion_min))
    return f"{duracion_min:.2f}".rstrip("0").rstrip(".")


def formatear_alarma(alarma: Alarma) -> str:
    """Formatea una alarma según: equipo_id | tipo_alarma | inicio | duracion_min."""
    inicio_str = alarma.inicio.strftime("%Y-%m-%d %H:%M:%S")
    duracion_str = formatear_duracion(alarma.duracion_min)
    return f"{alarma.equipo_id} | {alarma.tipo_alarma} | {inicio_str} | {duracion_str}"


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Detector de alarmas IoT sobre lecturas CSV."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=RUTA_CSV_DEFAULT,
        help="Ruta al archivo CSV de lecturas (por defecto: data/lecturas_24h.csv).",
    )
    parser.add_argument(
        "--rules",
        type=Path,
        default=RUTA_REGLAS_DEFAULT,
        help="Ruta al archivo JSON de reglas (por defecto: config/rules.json).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    resultado = cargar_lecturas(args.csv)
    reglas = cargar_reglas(args.rules)
    alarmas = evaluar_lecturas(resultado.lecturas, reglas)

    for alarma in alarmas:
        print(formatear_alarma(alarma))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
