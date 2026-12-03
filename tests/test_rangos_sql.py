"""El portal (contract.py) y el ETL (sp_validar_staging en PostgreSQL) deben rechazar las mismas lecturas.

Si alguien cambia un rango solo en Python, el portal aceptaría lecturas que el ETL manda a la cola de
anómalos (stg_observations), o al revés. Estas pruebas leen el SQL del procedimiento y lo comparan.
"""
import re
import unittest
from decimal import Decimal
from pathlib import Path

from contract import NUMBER_RULES, normalize_record
from test_contrato_lecturas import lectura

SQL = Path(__file__).resolve().parent.parent / "etl" / "sql" / "procedimientos_postgres.sql"


def reglas_del_sp():
    """Texto del paso «Rangos y reglas físicas» de sp_validar_staging."""
    texto = SQL.read_text(encoding="utf-8")
    inicio = texto.index("-- 4) Rangos y reglas físicas")
    return texto[inicio:texto.index("END", inicio)]


def rangos_del_sp():
    """{campo: (mínimo, máximo)} de cada «WHEN st.campo NOT BETWEEN a AND b»."""
    return {campo: (Decimal(minimo), Decimal(maximo)) for campo, minimo, maximo in
            re.findall(r"WHEN st\.(\w+) NOT BETWEEN (-?\d+(?:\.\d+)?) AND (-?\d+(?:\.\d+)?)", reglas_del_sp())}


class RangosIgualesTests(unittest.TestCase):
    def test_mismos_rangos_en_python_y_en_el_sp(self):
        sql = rangos_del_sp()
        for campo, (minimo, maximo) in NUMBER_RULES.items():
            if maximo is None:
                continue    # uv_index no tiene máximo propio: se revisa aparte
            with self.subTest(campo=campo):
                self.assertIn(campo, sql, f"sp_validar_staging no revisa el rango de {campo}")
                self.assertEqual(sql[campo], (Decimal(minimo), Decimal(maximo)),
                                 f"{campo}: contract.py y sp_validar_staging usan rangos distintos")

    def test_el_sp_no_revisa_campos_que_el_portal_no_conoce(self):
        extra = set(rangos_del_sp()) - set(NUMBER_RULES) - {"precipitation_period_minutes"}
        self.assertEqual(extra, set())

    def test_periodo_de_lluvia(self):
        self.assertEqual(rangos_del_sp()["precipitation_period_minutes"], (Decimal(1), Decimal(1440)))
        for valor in (1, 1440):
            normalize_record(lectura(precipitation_period_minutes=valor))
        for valor in (0, 1441):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                normalize_record(lectura(precipitation_period_minutes=valor))

    def test_reglas_que_no_son_rangos(self):
        reglas = " ".join(reglas_del_sp().split())
        # Índice UV: ninguno de los dos acepta negativos. (El tope de 999999 es solo un límite técnico.)
        self.assertIn("st.uv_index < 0", reglas)
        self.assertEqual(NUMBER_RULES["uv_index"][0], 0)
        # El punto de rocío no puede superar la temperatura.
        self.assertIn("st.dew_point_c > st.temperature_c", reglas)
        with self.assertRaises(ValueError):
            normalize_record(lectura(dew_point_c=Decimal("20.6")))
        # Máximo 6 decimales en cada medición.
        self.assertIn("> 6 THEN", reglas)
        with self.assertRaises(ValueError):
            normalize_record(lectura(pressure_hpa=Decimal("1018.1234567")))


if __name__ == "__main__":
    unittest.main()
