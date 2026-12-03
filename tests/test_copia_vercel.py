"""Vercel sirve los estilos, scripts y fuentes desde public/static/; en tu computadora Flask los toma de static/.

Si alguien cambia solo una de las dos carpetas, la versión publicada se ve distinta a la local sin que nadie
lo note. Esta prueba exige que sean copias idénticas.
"""
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LOCAL = RAIZ / "static"
VERCEL = RAIZ / "public" / "static"
IGNORADOS = {"Thumbs.db", "desktop.ini"}   # archivos que Windows crea solo


def archivos(carpeta):
    return {ruta.relative_to(carpeta).as_posix() for ruta in carpeta.rglob("*")
            if ruta.is_file() and not ruta.name.startswith(".") and ruta.name not in IGNORADOS}


class CopiaVercelTests(unittest.TestCase):
    def test_mismos_archivos_en_las_dos_carpetas(self):
        self.assertTrue(archivos(LOCAL), "static/ está vacía")
        self.assertEqual(archivos(LOCAL), archivos(VERCEL))

    def test_mismo_contenido(self):
        for nombre in sorted(archivos(LOCAL) & archivos(VERCEL)):
            with self.subTest(archivo=nombre):
                # Git en Windows puede cambiar los finales de línea (CRLF/LF): se comparan sin ellos.
                local = (LOCAL / nombre).read_bytes().replace(b"\r\n", b"\n")
                vercel = (VERCEL / nombre).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(local, vercel, f"public/static/{nombre} no es igual a static/{nombre}")


if __name__ == "__main__":
    unittest.main()
