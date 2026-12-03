"""Enlace «Skip to main content» (WCAG 2.4.1, saltar bloques).

Con el teclado, la primera tecla Tab muestra el enlace y Enter lleva directo al contenido, sin recorrer la
marca, las píldoras y todo el menú. Debe estar en cada página: la pública, la de registros, el inicio de
sesión, el panel completo y las páginas de error.
"""
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from services.endpoints import DemoClient
from test_aws_features import PASSWORD, RecordingAnalytics, mysql_double

RAIZ = Path(__file__).resolve().parent.parent
ENLACE = '<a class="saltar" href="#contenido">Skip to main content</a>'
ENFOCABLES = re.compile(r"<(a|button|input|select|textarea)[\s>]")
PUBLICAS = ("/", "/registros", "/login")
DEL_PANEL = ("/admin", "/records", "/add", "/import", "/admin/users", "/admin/audit", "/account/password",
             "/account/profile")


class SaltarAlContenidoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(self.temp.cleanup)
        self.store = mysql_double(self.temp.name + "/mysql.db", self)
        self.store.save_admin("admin@example.com", "Admin", PASSWORD)
        self.store.set_role("admin@example.com", "SUPERADMIN")     # para recorrer todas las páginas del panel
        self.app = create_app(DemoClient(seed=False), "lambda", auth_path=self.temp.name + "/local.sqlite3",
                              auth_store=self.store, analytics=RecordingAnalytics())
        self.app.testing = True
        self.web = self.app.test_client()

    def entrar(self):
        self.web.get("/login")
        with self.web.session_transaction() as s:
            csrf = s["csrf"]
        self.web.post("/login", data={"csrf": csrf, "username": "admin@example.com", "password": PASSWORD})

    def revisar(self, ruta, estado=200):
        r = self.web.get(ruta)
        self.assertEqual(r.status_code, estado, ruta)
        html = r.get_data(as_text=True)
        cuerpo = html[html.index("<body"):]
        primero = ENFOCABLES.search(cuerpo)
        self.assertTrue(cuerpo[primero.start():].startswith(ENLACE),
                        f"{ruta}: lo primero que se enfoca con Tab debe ser el enlace para saltar al contenido")
        self.assertEqual(html.count('id="contenido"'), 1, ruta)
        self.assertIn('<main id="contenido" tabindex="-1"', html, ruta)

    def test_paginas_publicas(self):
        for ruta in PUBLICAS:
            with self.subTest(ruta=ruta):
                self.revisar(ruta)

    def test_paginas_del_panel(self):
        self.entrar()
        for ruta in DEL_PANEL:
            with self.subTest(ruta=ruta):
                self.revisar(ruta)

    def test_pagina_de_error(self):
        self.revisar("/no-existe", estado=404)

    def test_el_enlace_se_ve_al_recibir_el_foco(self):
        for archivo in ("static/style.css", "public/static/style.css"):
            css = (RAIZ / archivo).read_text(encoding="utf-8")
            with self.subTest(archivo=archivo):
                self.assertIn(".saltar{position:absolute;top:-100px", css)
                self.assertIn(".saltar:focus{top:12px}", css)


if __name__ == "__main__":
    unittest.main()
