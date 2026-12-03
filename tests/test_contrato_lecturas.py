"""Reglas de validación de una lectura (contract.normalize_record).

El formulario, la importación CSV/JSON, la API REST y las Lambdas validan con contract.py, así que
estas reglas son las mismas en todo el sistema. Cada prueba fija una regla para que un cambio
accidental se note antes de llegar a AWS.
"""
import unittest
import uuid
from decimal import Decimal

from contract import NUMBER_RULES, WIND, normalize_record

# Límites físicos acordados (mínimo, máximo); None = sin máximo propio. Se escriben aquí a propósito:
# si alguien cambia un rango en contract.py, esta prueba lo obliga a hacerlo de forma consciente.
RANGOS = {
    "temperature_c": (-100, 70), "feels_like_c": (-120, 100), "humidity_pct": (0, 100),
    "pressure_hpa": (100, 1200), "wind_speed_kmh": (0, 500), "precipitation_mm": (0, 5000),
    "cloud_cover_pct": (0, 100), "visibility_km": (0, 1000), "uv_index": (0, None), "dew_point_c": (-120, 70),
}


def lectura(**cambios):
    """Una lectura válida de la CDMX; cada prueba cambia solo lo que revisa."""
    datos = dict(location_id="LOC-CDMX", station_id="ST-CDMX-OM", source_id="SRC-MANUAL",
                 condition_id="COND-CLEAR", timestamp_utc="2026-12-02T18:00:00Z",
                 temperature_c=Decimal("20.5"), feels_like_c=Decimal("19.8"), humidity_pct=Decimal("45"),
                 pressure_hpa=Decimal("1018.2"), wind_speed_kmh=Decimal("12"), wind_direction="NE",
                 precipitation_mm=Decimal("0"), precipitation_period_minutes=60,
                 cloud_cover_pct=Decimal("10"), visibility_km=Decimal("10"), uv_index=Decimal("3.5"),
                 dew_point_c=Decimal("8.1"))
    datos.update(cambios)
    return datos


class LecturaValidaTests(unittest.TestCase):
    def test_lectura_valida_se_normaliza(self):
        r = normalize_record(lectura(wind_direction=" ne "))
        self.assertEqual(r["temperature_c"], Decimal("20.5"))
        self.assertEqual(r["wind_direction"], "NE")
        self.assertEqual(r["timestamp_utc"], "2026-12-02T18:00:00Z")
        self.assertIsInstance(r["precipitation_period_minutes"], int)
        self.assertEqual(uuid.UUID(r["record_id"]).version, 4)

    def test_record_id(self):
        self.assertEqual(normalize_record(lectura(record_id="REG-001"))["record_id"], "REG-001")
        for malo in ("id con espacios", "a" * 65, "", 7):
            with self.subTest(record_id=malo), self.assertRaisesRegex(ValueError, "Invalid record ID"):
                normalize_record(lectura(record_id=malo))

    def test_valores_por_defecto_de_la_importacion(self):
        """La importación completa estación, fuente y periodo solo si la fila no los trae."""
        fila = lectura()
        for campo in ("station_id", "source_id", "precipitation_period_minutes"):
            del fila[campo]
        r = normalize_record(fila, station_id="ST-CDMX-OM", source_id="SRC-MANUAL", precipitation_period_minutes=60)
        self.assertEqual((r["station_id"], r["source_id"], r["precipitation_period_minutes"]),
                         ("ST-CDMX-OM", "SRC-MANUAL", 60))
        r = normalize_record(lectura(source_id="SRC-OPENMETEO"), source_id="SRC-MANUAL")
        self.assertEqual(r["source_id"], "SRC-OPENMETEO")


class RangosTests(unittest.TestCase):
    def test_se_validan_todas_las_mediciones(self):
        self.assertEqual(set(NUMBER_RULES), set(RANGOS))

    def test_limites_de_cada_medicion(self):
        """Los extremos se aceptan y una millonésima afuera se rechaza."""
        un_paso = Decimal("0.000001")
        for campo, (minimo, maximo) in RANGOS.items():
            # Temperatura alta y punto de rocío bajo: así la regla del rocío no se mezcla con la del rango.
            base = dict(temperature_c=Decimal(70), dew_point_c=Decimal(-120))
            maximo = Decimal("999999.999999") if maximo is None else Decimal(maximo)
            for valor in (Decimal(minimo), maximo):
                with self.subTest(campo=campo, valor=valor):
                    self.assertEqual(normalize_record(lectura(**{**base, campo: valor}))[campo], valor)
            for valor in (Decimal(minimo) - un_paso, maximo + un_paso):
                with self.subTest(campo=campo, valor=valor), \
                        self.assertRaisesRegex(ValueError, f"{campo} is outside its configured range"):
                    normalize_record(lectura(**{**base, campo: valor}))

    def test_punto_de_rocio_no_supera_la_temperatura(self):
        self.assertEqual(normalize_record(lectura(dew_point_c=Decimal("20.5")))["dew_point_c"], Decimal("20.5"))
        with self.assertRaisesRegex(ValueError, "Dew point exceeds temperature"):
            normalize_record(lectura(dew_point_c=Decimal("20.6")))

    def test_periodo_de_lluvia_entero_de_1_a_1440_minutos(self):
        for valor, esperado in ((1, 1), (1440, 1440), (Decimal("60.0"), 60)):
            with self.subTest(valor=valor):
                self.assertEqual(normalize_record(lectura(precipitation_period_minutes=valor))
                                 ["precipitation_period_minutes"], esperado)
        for valor in (0, 1441, Decimal("30.5"), -60):
            with self.subTest(valor=valor), self.assertRaisesRegex(ValueError, "between 1 and 1440 minutes"):
                normalize_record(lectura(precipitation_period_minutes=valor))


class TiposDeDatoTests(unittest.TestCase):
    def test_maximo_seis_decimales_y_numeros_finitos(self):
        self.assertEqual(normalize_record(lectura(humidity_pct=Decimal("45.123456")))["humidity_pct"],
                         Decimal("45.123456"))
        for valor in (Decimal("45.1234567"), Decimal("NaN"), Decimal("Infinity"), float("inf")):
            with self.subTest(valor=valor), self.assertRaisesRegex(ValueError, "at most six decimal places"):
                normalize_record(lectura(humidity_pct=valor))

    def test_texto_solo_se_acepta_en_la_importacion(self):
        """Las celdas de un CSV llegan como texto; el formulario y la API deben mandar números."""
        with self.assertRaisesRegex(ValueError, "humidity_pct must be a number"):
            normalize_record(lectura(humidity_pct="45"))
        self.assertEqual(normalize_record(lectura(humidity_pct="45.5"), allow_text=True)["humidity_pct"],
                         Decimal("45.5"))
        for valor in ("abc", "", "4,5"):
            with self.subTest(valor=valor), self.assertRaisesRegex(ValueError, "must be a number"):
                normalize_record(lectura(humidity_pct=valor), allow_text=True)
        with self.assertRaisesRegex(ValueError, "is too long"):
            normalize_record(lectura(humidity_pct="1" * 65), allow_text=True)

    def test_verdadero_y_falso_no_son_numeros(self):
        for valor in (True, False):
            with self.subTest(valor=valor), self.assertRaisesRegex(ValueError, "humidity_pct must be a number"):
                normalize_record(lectura(humidity_pct=valor))


class VientoTests(unittest.TestCase):
    def test_las_16_direcciones(self):
        self.assertEqual(len(WIND), 16)
        for rumbo in WIND:
            with self.subTest(rumbo=rumbo):
                self.assertEqual(normalize_record(lectura(wind_direction=rumbo.lower()))["wind_direction"], rumbo)

    def test_abreviaturas_en_espanol(self):
        """Oeste se escribe con O en español: SO, NO, ONO… se guardan como SW, NW, WNW…"""
        casos = {"O": "W", "SO": "SW", "NO": "NW", "SSO": "SSW", "OSO": "WSW", "ONO": "WNW", "NNO": "NNW"}
        for espanol, ingles in casos.items():
            with self.subTest(rumbo=espanol):
                self.assertEqual(normalize_record(lectura(wind_direction=espanol))["wind_direction"], ingles)

    def test_direcciones_invalidas(self):
        for rumbo in ("NORTE", "X", "", "N E"):
            with self.subTest(rumbo=rumbo), self.assertRaisesRegex(ValueError, "Invalid wind direction"):
                normalize_record(lectura(wind_direction=rumbo))
        with self.assertRaisesRegex(ValueError, "Wind direction must be text"):
            normalize_record(lectura(wind_direction=90))


class CamposTests(unittest.TestCase):
    def test_campos_faltantes_y_desconocidos(self):
        fila = lectura()
        del fila["humidity_pct"]
        with self.assertRaisesRegex(ValueError, "Missing fields: humidity_pct"):
            normalize_record(fila)
        with self.assertRaisesRegex(ValueError, "Unknown fields: notes"):
            normalize_record(lectura(notes="extra"))
        with self.assertRaisesRegex(ValueError, "Expected one record object"):
            normalize_record([lectura()])

    def test_identificadores(self):
        for campo in ("location_id", "station_id", "source_id", "condition_id"):
            for malo in ("LOC CDMX", "LOC/CDMX", "", "x" * 65, 5):
                with self.subTest(campo=campo, valor=malo), \
                        self.assertRaisesRegex(ValueError, f"{campo} must contain 1-64 letters"):
                    normalize_record(lectura(**{campo: malo}))

    def test_llaves_en_espanol_solo_al_migrar(self):
        """Los nombres viejos en español solo se aceptan con legacy=True (migración de la versión 1)."""
        fila = lectura()
        fila["temperatura"] = fila.pop("temperature_c")
        self.assertEqual(normalize_record(fila, legacy=True)["temperature_c"], Decimal("20.5"))
        with self.assertRaisesRegex(ValueError, "Unknown fields: temperatura"):
            normalize_record(fila)
        with self.assertRaisesRegex(ValueError, "Conflicting legacy and English field: temperature_c"):
            normalize_record(lectura(temperatura=Decimal("20.5")), legacy=True)


if __name__ == "__main__":
    unittest.main()
