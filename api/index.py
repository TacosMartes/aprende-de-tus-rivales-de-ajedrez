"""Entrada serverless para Vercel: reutiliza el manejador de app.py.
En Vercel los datos viven en Vercel Blob (privado, ajedrez/datos.json)
si el almacén está conectado al proyecto (BLOB_READ_WRITE_TOKEN):
así los rivales y partidas sobreviven a recargas y despliegues.
Sin Blob, el SQLite de /tmp es solo un respaldo temporal."""
import os, sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs
sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.setdefault("AJEDREZ_DB", "/tmp/ajedrez.db")
import app
app.DB = Path("/tmp/ajedrez.db")


class handler(app.H):
    def _restaurar_ruta(self):
        u = urlparse(self.path)
        ruta = parse_qs(u.query).get("ruta", [None])[0]
        if ruta:
            self.path = ruta

    def do_GET(self):
        self._restaurar_ruta(); super().do_GET()

    def do_POST(self):
        self._restaurar_ruta(); super().do_POST()

    def do_DELETE(self):
        self._restaurar_ruta(); super().do_DELETE()
