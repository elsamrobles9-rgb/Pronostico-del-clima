"""Fechas en UTC, JSON estricto y formato de DynamoDB (contract.py).

Todas las lecturas se guardan en UTC y a minuto exacto (la llave de DynamoDB es ubicación + fecha), y
los números viajan como Decimal para no perder precisión al pasar por float.
"""
import unittest
from decimal import Decimal

from contract import content_hash, dumps, from_attribute, load_json, normalize_record, normalize_time, to_attribute
from test_contrato_lecturas import lectura


class FechasTests(unittest.TestCase):
    def test_convierte_a_utc_y_quita_los_segundos(self):
        casos = {
            "2026-12-02T12:00:00-06:00": "2026-12-02T18:00:00Z",     # hora de la CDMX
            "2026-12-02T18:00Z": "2026-12-02T18:00:00Z",             # los segundos son opcionales
            "2026-12-02T18:00:59.999999Z": "2026-12-02T18:00:00Z",   # se truncan, no se redondean
            "2026-12-31T23:30:00-06:00": "2027-01-01T05:30:00Z",     # cambia de año al pasar a UTC
            "2026-12-02T18:00:00+05:30": "2026-12-02T12:30:00Z",     # desfases con media hora
        }
        for texto, esperado in casos.items():
            with self.subTest(fecha=texto):
                self.assertEqual(normalize_time(texto), esperado)

    def test_desfases_de_utc(self):
        """Los desfases reales van de -14:00 a +14:00."""
        self.assertEqual(normalize_time("2026-12-02T18:00:00+14:00"), "2026-12-02T04:00:00Z")
        self.assertEqual(normalize_time("2026-12-02T18:00:00-14:00"), "2026-12-03T08:00:00Z")
        for texto in ("2026-12-02T18:00:00+14:30", "2026-12-02T18:00:00+15:00", "2026-12-02T18:00:00+05:60"):
            with self.subTest(fecha=texto), self.assertRaisesRegex(ValueError, "Invalid UTC offset"):
                normalize_time(texto)

    def test_sin_zona_horaria_solo_con_el_desfase_historico(self):
        with self.assertRaisesRegex(ValueError, "Timezone missing"):
            normalize_time("2026-12-02T18:00:00")
        self.assertEqual(normalize_time("2026-12-02T18:00:00", "-06:00"), "2026-12-03T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "Timezone missing"):
            normalize_time("2026-12-02T18:00:00", "-6")
        with self.assertRaisesRegex(ValueError, "Invalid UTC offset"):
            normalize_time("2026-12-02T18:00:00", "+15:00")

    def test_formatos_que_no_son_iso_8601(self):
        for valor in ("02/12/2026 18:00", "2026-12-02 18:00:00Z", "2026-12-02T18:00:00.1234567Z", 1733162400, None):
            with self.subTest(fecha=valor), self.assertRaisesRegex(ValueError, "ISO 8601"):
                normalize_time(valor)
        for valor in ("2026-13-02T18:00:00Z", "2026-02-30T10:00Z"):
            with self.subTest(fecha=valor), self.assertRaises(ValueError):
                normalize_time(valor)

    def test_la_lectura_guarda_la_fecha_normalizada(self):
        r = normalize_record(lectura(timestamp_utc="2026-12-02T12:00:30-06:00"))
        self.assertEqual(r["timestamp_utc"], "2026-12-02T18:00:00Z")


class JsonTests(unittest.TestCase):
    def test_numeros_exactos_sin_float(self):
        datos = load_json('{"x": 0.1, "y": 0.2, "n": 3}')
        self.assertEqual(datos, {"x": Decimal("0.1"), "y": Decimal("0.2"), "n": Decimal("3")})
        self.assertEqual(datos["x"] + datos["y"], Decimal("0.3"))   # con float daría 0.30000000000000004

    def test_rechaza_claves_repetidas_y_numeros_no_finitos(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON field: a"):
            load_json('{"a": 1, "a": 2}')
        for texto in ("NaN", '{"x": Infinity}', "-Infinity"):
            with self.subTest(json=texto), self.assertRaisesRegex(ValueError, "Non-finite"):
                load_json(texto)

    def test_dumps_ordena_las_claves_y_respeta_los_decimales(self):
        self.assertEqual(dumps({"b": Decimal("1.50"), "a": "Ñu"}), '{"a":"Ñu","b":1.5}')
        self.assertEqual(dumps([Decimal("0.000"), Decimal("1E+2"), None, True]), "[0,100,null,true]")
        for valor in (Decimal("NaN"), float("nan")):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                dumps(valor)

    def test_huella_ignora_el_id_y_cambia_con_los_datos(self):
        """La huella (content_hash) detecta si una lectura repetida trae algo nuevo (si no, la API da 409)."""
        uno = normalize_record(lectura(record_id="REG-1"))
        otro = normalize_record(lectura(record_id="REG-2"))
        distinto = normalize_record(lectura(record_id="REG-1", humidity_pct=Decimal("46")))
        self.assertRegex(content_hash(uno), r"^[0-9a-f]{64}$")
        self.assertEqual(content_hash(uno), content_hash(otro))
        self.assertNotEqual(content_hash(uno), content_hash(distinto))


class DynamoTests(unittest.TestCase):
    def test_ida_y_vuelta(self):
        valor = {"t": Decimal("20.5"), "ok": True, "nada": None, "lista": [Decimal("1"), "x"], "m": {"a": "b"}}
        atributo = to_attribute(valor)
        self.assertEqual(atributo["M"]["t"], {"N": "20.5"})
        self.assertEqual(from_attribute(atributo), valor)

    def test_no_acepta_float_ni_tipos_desconocidos(self):
        """Un float como 20.5 podría guardarse como 20.499999…: se exige Decimal."""
        with self.assertRaisesRegex(ValueError, "Unsupported DynamoDB value"):
            to_attribute(20.5)
        with self.assertRaisesRegex(ValueError, "Unsupported DynamoDB type: B"):
            from_attribute({"B": "eA=="})
        for malo in ({"S": "a", "N": "1"}, "S"):
            with self.subTest(atributo=malo), self.assertRaisesRegex(ValueError, "Invalid DynamoDB attribute"):
                from_attribute(malo)


if __name__ == "__main__":
    unittest.main()
