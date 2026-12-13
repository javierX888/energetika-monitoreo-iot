"""Tests unitarios y de integración para el motor de alarmas y la CLI."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import detector
from engine import evaluator
from engine.evaluator import Alarma, cargar_reglas, evaluar_lecturas, registrar_evaluador
from engine.loader import Lectura, cargar_lecturas

BASE_DIR = Path(__file__).resolve().parent.parent


def _crear_serie(
    equipo_id: str,
    inicio: datetime,
    minutos_y_temps: list[tuple[int, float]],
    estado: str = "on",
) -> list[Lectura]:
    return [
        Lectura(
            timestamp=inicio + timedelta(minutes=offset),
            equipo_id=equipo_id,
            temperatura_c=temp,
            estado=estado,
        )
        for offset, temp in minutos_y_temps
    ]


class TestUmbralSostenido:
    def _regla_temperatura_alta(self) -> dict:
        return {
            "nombre": "temperatura_alta_sostenida",
            "tipo": "umbral_sostenido",
            "parametros": {
                "campo": "temperatura_c",
                "operador": ">",
                "umbral": 8.0,
                "duracion_min": 30,
            },
        }

    def test_exactamente_30_min_no_dispara_alarma(self) -> None:
        inicio = datetime(2026, 12, 11, 10, 0, 0)
        # 00, 05, 10, 15, 20, 25, 30 -> duración 30 min exactos (no > 30)
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [(m, 9.0) for m in range(0, 35, 5)] + [(35, 4.0)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_temperatura_alta()])

        assert alarmas == []

    def test_35_min_continuos_dispara_alarma(self) -> None:
        inicio = datetime(2026, 12, 11, 10, 0, 0)
        # 00..35 cada 5 min -> duración 35 min (> 30)
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [(m, 8.5) for m in range(0, 40, 5)] + [(40, 4.0)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_temperatura_alta()])

        assert alarmas == [
            Alarma(
                equipo_id="EQ_01",
                tipo_alarma="temperatura_alta_sostenida",
                inicio=inicio,
                duracion_min=35.0,
            )
        ]

    def test_umbral_estricto_no_incluye_igualdad(self) -> None:
        inicio = datetime(2026, 12, 11, 10, 0, 0)
        # temperatura_c == 8.0 no cumple > 8.0
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [(m, 8.0) for m in range(0, 45, 5)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_temperatura_alta()])

        assert alarmas == []

    def test_interrupcion_reinicia_ventana_sostenida(self) -> None:
        inicio = datetime(2026, 12, 11, 10, 0, 0)
        # 25 min > 8, lectura normal en minuto 30, luego 25 min > 8
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [
                (0, 9.0),
                (5, 9.1),
                (10, 9.2),
                (15, 9.0),
                (20, 9.0),
                (25, 9.0),
                (30, 5.0),
                (35, 9.0),
                (40, 9.0),
                (45, 9.0),
                (50, 9.0),
                (55, 9.0),
                (60, 9.0),
            ],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_temperatura_alta()])

        assert alarmas == []

    def test_ventana_abierta_al_final_de_la_serie_dispara_alarma(self) -> None:
        inicio = datetime(2026, 12, 11, 23, 20, 0)
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [(m, 9.5) for m in range(0, 40, 5)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_temperatura_alta()])

        assert alarmas == [
            Alarma(
                equipo_id="EQ_01",
                tipo_alarma="temperatura_alta_sostenida",
                inicio=inicio,
                duracion_min=35.0,
            )
        ]


class TestBrechaReporte:
    def _regla_sin_reporte(self) -> dict:
        return {
            "nombre": "equipo_sin_reporte",
            "tipo": "brecha_reporte",
            "parametros": {"brecha_max_min": 15},
        }

    def test_brecha_exacta_15_min_no_dispara_alarma(self) -> None:
        inicio = datetime(2026, 12, 11, 8, 0, 0)
        lecturas = _crear_serie(
            "EQ_04",
            inicio,
            [(0, 3.5), (15, 3.6), (30, 3.7)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_sin_reporte()])

        assert alarmas == []

    def test_brecha_20_min_dispara_alarma(self) -> None:
        inicio = datetime(2026, 12, 11, 8, 0, 0)
        lecturas = _crear_serie(
            "EQ_04",
            inicio,
            [(0, 3.5), (5, 3.6), (25, 3.7)],
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_sin_reporte()])

        assert alarmas == [
            Alarma(
                equipo_id="EQ_04",
                tipo_alarma="equipo_sin_reporte",
                inicio=inicio + timedelta(minutes=5),
                duracion_min=20.0,
            )
        ]

    def test_brechas_se_evaluan_independientemente_por_equipo(self) -> None:
        inicio = datetime(2026, 12, 11, 8, 0, 0)
        lecturas = _crear_serie("EQ_01", inicio, [(0, 3.5), (5, 3.6)]) + _crear_serie(
            "EQ_02", inicio + timedelta(hours=3), [(0, 4.0), (5, 4.1)]
        )

        alarmas = evaluar_lecturas(lecturas, [self._regla_sin_reporte()])

        assert alarmas == []


class TestExtensibilidadRegistryYJson:
    def test_regla_extra_en_json_sin_modificar_codigo(self, tmp_path: Path) -> None:
        rules_path = tmp_path / "rules_extra.json"
        reglas_base = cargar_reglas(BASE_DIR / "config" / "rules.json")
        reglas_con_extra = [
            *reglas_base,
            {
                "nombre": "temperatura_baja_sostenida",
                "tipo": "umbral_sostenido",
                "descripcion": "Temperatura menor a 2°C por más de 10 minutos",
                "parametros": {
                    "campo": "temperatura_c",
                    "operador": "<",
                    "umbral": 2.0,
                    "duracion_min": 10,
                },
            },
        ]
        rules_path.write_text(
            json.dumps({"reglas": reglas_con_extra}),
            encoding="utf-8",
        )

        inicio = datetime(2026, 12, 11, 6, 0, 0)
        lecturas = _crear_serie(
            "EQ_01",
            inicio,
            [(0, 1.5), (5, 1.4), (10, 1.3), (15, 1.2), (20, 3.5)],
        )

        reglas_cargadas = cargar_reglas(rules_path)
        alarmas = evaluar_lecturas(lecturas, reglas_cargadas)

        assert alarmas == [
            Alarma(
                equipo_id="EQ_01",
                tipo_alarma="temperatura_baja_sostenida",
                inicio=inicio,
                duracion_min=15.0,
            )
        ]

    def test_registrar_nuevo_tipo_en_registry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        copia_registro = dict(evaluator._REGISTRO_EVALUADORES)
        monkeypatch.setattr(evaluator, "_REGISTRO_EVALUADORES", copia_registro)

        @registrar_evaluador("estado_apagado_puntual")
        def _evaluar_apagado(lecturas_equipo: list[Lectura], regla: dict) -> list[Alarma]:
            return [
                Alarma(
                    equipo_id=l.equipo_id,
                    tipo_alarma=regla["nombre"],
                    inicio=l.timestamp,
                    duracion_min=0.0,
                )
                for l in lecturas_equipo
                if l.estado == regla["parametros"]["estado"]
            ]

        inicio = datetime(2026, 12, 11, 12, 0, 0)
        lecturas = [
            Lectura(inicio, "EQ_03", 4.5, "on"),
            Lectura(inicio + timedelta(minutes=5), "EQ_03", 4.5, "off"),
        ]
        regla = {
            "nombre": "equipo_apagado",
            "tipo": "estado_apagado_puntual",
            "parametros": {"estado": "off"},
        }

        alarmas = evaluar_lecturas(lecturas, [regla])

        assert alarmas == [
            Alarma(
                equipo_id="EQ_03",
                tipo_alarma="equipo_apagado",
                inicio=inicio + timedelta(minutes=5),
                duracion_min=0.0,
            )
        ]

    def test_tipo_de_regla_desconocido_lanza_error(self) -> None:
        inicio = datetime(2026, 12, 11, 12, 0, 0)
        lecturas = [Lectura(inicio, "EQ_01", 4.0, "on")]
        regla_invalida = {
            "nombre": "regla_x",
            "tipo": "tipo_inexistente",
            "parametros": {},
        }

        with pytest.raises(ValueError, match="tipo_inexistente"):
            evaluar_lecturas(lecturas, [regla_invalida])


class TestIntegracionLecturas24h:
    def test_detecta_alarmas_esperadas_en_lecturas_24h(self) -> None:
        resultado = cargar_lecturas(BASE_DIR / "data" / "lecturas_24h.csv")
        reglas = cargar_reglas(BASE_DIR / "config" / "rules.json")

        alarmas = evaluar_lecturas(resultado.lecturas, reglas)

        assert alarmas == [
            Alarma(
                equipo_id="EQ_02",
                tipo_alarma="temperatura_alta_sostenida",
                inicio=datetime(2026, 12, 11, 14, 20, 0),
                duracion_min=40.0,
            ),
            Alarma(
                equipo_id="EQ_04",
                tipo_alarma="equipo_sin_reporte",
                inicio=datetime(2026, 12, 11, 9, 0, 0),
                duracion_min=35.0,
            ),
        ]

    def test_cli_detector_imprime_formato_esperado(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        exit_code = detector.main([])

        assert exit_code == 0
        lineas = capsys.readouterr().out.strip().splitlines()
        assert lineas == [
            "EQ_02 | temperatura_alta_sostenida | 2026-12-11 14:20:00 | 40",
            "EQ_04 | equipo_sin_reporte | 2026-12-11 09:00:00 | 35",
        ]
