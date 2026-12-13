"""Tests unitarios y de integración para la capa de ingesta (engine/loader.py)."""

from datetime import datetime
from pathlib import Path

import pytest

from engine.loader import Lectura, cargar_lecturas, parse_temperatura


class TestParseTemperatura:
    @pytest.mark.parametrize(
        ("valor", "esperado"),
        [
            ("3.11", 3.11),
            (" 4.0 ", 4.0),
            ("-1.25", -1.25),
            ("0", 0.0),
        ],
    )
    def test_float_normal(self, valor: str, esperado: float) -> None:
        temp, sanitizada = parse_temperatura(valor)
        assert temp == pytest.approx(esperado)
        assert sanitizada is False

    @pytest.mark.parametrize(
        ("valor", "esperado"),
        [
            ("2026-08-09", 9.8),
            ("2026-05-12", 12.5),
            (" 2026-11-03 ", 3.11),
        ],
    )
    def test_fecha_corrupta_se_reconstruye(self, valor: str, esperado: float) -> None:
        temp, sanitizada = parse_temperatura(valor)
        assert temp == pytest.approx(esperado)
        assert sanitizada is True

    @pytest.mark.parametrize(
        "valor",
        [
            "",
            "   ",
            None,
            "N/A",
            "error",
            "NaN",
            "inf",
            "-inf",
            "2026-13-45",
            "09/08/2026",
        ],
    )
    def test_valor_invalido_es_irrecuperable(self, valor: str | None) -> None:
        temp, sanitizada = parse_temperatura(valor)
        assert temp is None
        assert sanitizada is False


class TestCargarLecturas:
    def test_sanitizacion_y_omision_de_invalidos(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "lecturas.csv"
        csv_file.write_text(
            "timestamp,equipo_id,temperatura_c,estado\n"
            "2026-12-11 00:00:00,EQ_01,3.11,on\n"
            "2026-12-11 00:05:00,EQ_01,2026-08-09,on\n"
            "2026-12-11 00:10:00,EQ_01,INVALIDO,on\n"
            "2026-12-11 00:15:00,EQ_01,,off\n"
            "2026-12-11 00:20:00,EQ_01,2026-04-07,off\n",
            encoding="utf-8",
        )

        resultado = cargar_lecturas(csv_file)

        assert len(resultado.lecturas) == 3
        assert resultado.filas_sanitizadas == 2
        assert resultado.filas_omitidas == 2
        assert [l.temperatura_c for l in resultado.lecturas] == pytest.approx(
            [3.11, 9.8, 7.4]
        )

    def test_orden_por_equipo_y_timestamp(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "desordenado.csv"
        csv_file.write_text(
            "timestamp,equipo_id,temperatura_c,estado\n"
            "2026-12-11 00:15:00,EQ_02,4.20,on\n"
            "2026-12-11 00:10:00,EQ_01,3.50,on\n"
            "2026-12-11 00:00:00,EQ_02,4.00,on\n"
            "2026-12-11 00:05:00,EQ_01,2026-08-09,off\n"
            "2026-12-11 00:00:00,EQ_01,3.10,on\n",
            encoding="utf-8",
        )

        resultado = cargar_lecturas(csv_file)

        esperado = [
            Lectura(datetime(2026, 12, 11, 0, 0, 0), "EQ_01", 3.10, "on"),
            Lectura(datetime(2026, 12, 11, 0, 5, 0), "EQ_01", 9.8, "off"),
            Lectura(datetime(2026, 12, 11, 0, 10, 0), "EQ_01", 3.50, "on"),
            Lectura(datetime(2026, 12, 11, 0, 0, 0), "EQ_02", 4.00, "on"),
            Lectura(datetime(2026, 12, 11, 0, 15, 0), "EQ_02", 4.20, "on"),
        ]
        assert resultado.lecturas == esperado
        assert resultado.filas_sanitizadas == 1
        assert resultado.filas_omitidas == 0

    def test_carga_csv_real_del_proyecto(self) -> None:
        ruta_real = Path(__file__).resolve().parent.parent / "data" / "lecturas_24h.csv"
        resultado = cargar_lecturas(ruta_real)

        assert len(resultado.lecturas) > 0
        claves = [(l.equipo_id, l.timestamp) for l in resultado.lecturas]
        assert claves == sorted(claves)
        assert all(isinstance(l.temperatura_c, float) for l in resultado.lecturas)
