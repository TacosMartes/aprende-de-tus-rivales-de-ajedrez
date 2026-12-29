"""Aprende de tus rivales en ajedrez: Python + SQLite.
Ejecutar: python3 app.py -> http://localhost:8000

Guardas perfiles de rivales y las partidas que juegas contra cada uno
(moviendo tú todas las piezas en el tablero, como en la partida real).
El bot aprende de las partidas guardadas de ese rival y te sugiere
movimientos para vencerle.

Inicio de sesión con Google obligatorio en la web publicada: al entrar
sale primero la ventana de iniciar sesión y sin sesión no se puede hacer
nada. Con GOOGLE_CLIENT_ID configurada, la API rechaza (401) cualquier
petición sin token válido y los rivales/partidas quedan ligados a tu
cuenta de Google. Solo en local (python3 app.py en localhost sin esa
variable) hay modo de un usuario para poder probarlo.
"""
import json, os, sqlite3, time, urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, urlencode

BASE = Path(__file__).parent
DB = Path(os.environ.get("AJEDREZ_DB", BASE / "ajedrez.db"))
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS usuarios(
      sub TEXT PRIMARY KEY, nombre TEXT DEFAULT '', foto TEXT DEFAULT '')""")
    con.execute("""CREATE TABLE IF NOT EXISTS rivales(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      propietario_sub TEXT NOT NULL,
      nombre TEXT NOT NULL,
      como_juega TEXT DEFAULT '',
      creado TEXT DEFAULT CURRENT_TIMESTAMP)""")
    con.execute("""CREATE TABLE IF NOT EXISTS partidas(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      rival_id INTEGER NOT NULL REFERENCES rivales(id),
      propietario_sub TEXT NOT NULL,
      mi_color TEXT DEFAULT 'blancas',
      resultado TEXT DEFAULT '',
      movimientos TEXT DEFAULT '[]',
      creado TEXT DEFAULT CURRENT_TIMESTAMP)""")
    return con


def usuario_google(cabeceras):
    """None = Google no configurado; False = sesión no válida; dict = usuario."""
    if not GOOGLE_CLIENT_ID:
        return None
    auth = cabeceras.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return False
    try:
        url = "https://oauth2.googleapis.com/tokeninfo?" + urlencode({"id_token": auth[7:]})
        with urllib.request.urlopen(url, timeout=10) as r:
            datos = json.loads(r.read().decode())
    except Exception:
        return False
    if datos.get("aud") != GOOGLE_CLIENT_ID:
        return False
    if datos.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        return False
    try:
        if int(datos.get("exp", 0)) <= time.time():
            return False
    except (TypeError, ValueError):
        return False
    if not datos.get("sub"):
        return False
    # Solo se guarda nombre y foto de la cuenta, nunca el correo.
    return {"sub": datos["sub"], "nombre": datos.get("name", ""), "foto": datos.get("picture", "")}


def propietario(cabeceras):
    """Devuelve (sub, error). En modo local sin Google, sub='local'."""
    usuario = usuario_google(cabeceras)
    if usuario is None:
        return "local", None
    if usuario is False:
        return None, "inicia sesión con Google"
    with db() as con:
        con.execute("INSERT INTO usuarios(sub,nombre,foto) VALUES(?,?,?) "
                    "ON CONFLICT(sub) DO UPDATE SET nombre=excluded.nombre, foto=excluded.foto",
                    (usuario["sub"], usuario["nombre"], usuario["foto"]))
        con.commit()
    return usuario["sub"], None


def estadisticas(partidas, mi_color_defecto="blancas"):
    """Lo que el bot aprende de un rival a partir de sus partidas guardadas."""
    aperturas, piezas_rival, destinos_rival, capturas_rival = Counter(), Counter(), Counter(), Counter()
    resultados = Counter()
    for p in partidas:
        resultados[p["resultado"] or "sin terminar"] += 1
        color_rival = "negras" if p["mi_color"] == "blancas" else "blancas"
        for i, m in enumerate(p["movimientos"]):
            if m.get("color") != color_rival:
                continue
            if i < 2:
                aperturas[m.get("notacion", "")] += 1
            piezas_rival[m.get("pieza", "")] += 1
            destinos_rival[m.get("a", "")] += 1
            if m.get("captura"):
                capturas_rival[m["captura"]] += 1
    return {
        "partidas": len(partidas),
        "resultados": dict(resultados),
        "aperturas_frecuentes": aperturas.most_common(5),
        "piezas_que_mas_mueve": piezas_rival.most_common(5),
        "casillas_favoritas": destinos_rival.most_common(5),
        "piezas_que_mas_captura": capturas_rival.most_common(5),
    }


class H(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _cuerpo(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(n).decode() or "{}")
        except Exception:
            return {}

    def _rival_propio(self, con, sub, rival_id):
        return con.execute("SELECT * FROM rivales WHERE id=? AND propietario_sub=?",
                           (rival_id, sub)).fetchone()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/config":
            return self._json({"google_client_id": GOOGLE_CLIENT_ID or None})
        if u.path in ("/", "/index.html"):
            f = BASE / "index.html"
            if not f.exists():
                return self._json({"error": "falta index.html"}, 404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        sub, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        partes = [p for p in u.path.split("/") if p]
        with db() as con:
            if partes == ["api", "rivales"]:
                filas = con.execute(
                    """SELECT r.*, COUNT(p.id) AS num_partidas FROM rivales r
                       LEFT JOIN partidas p ON p.rival_id = r.id
                       WHERE r.propietario_sub = ? GROUP BY r.id ORDER BY r.id DESC""",
                    (sub,)).fetchall()
                return self._json([dict(r) for r in filas])
            if len(partes) == 4 and partes[:2] == ["api", "rivales"] and partes[3] in ("partidas", "consejo"):
                rival = self._rival_propio(con, sub, partes[2])
                if not rival:
                    return self._json({"error": "rival no encontrado"}, 404)
                filas = con.execute(
                    "SELECT * FROM partidas WHERE rival_id=? AND propietario_sub=? ORDER BY id DESC",
                    (partes[2], sub)).fetchall()
                partidas = []
                for r in filas:
                    p = dict(r)
                    try:
                        p["movimientos"] = json.loads(p["movimientos"] or "[]")
                    except Exception:
                        p["movimientos"] = []
                    partidas.append(p)
                if partes[3] == "partidas":
                    return self._json(partidas)
                return self._json({"rival": dict(rival), "estadisticas": estadisticas(partidas)})
        return self._json({"error": "ruta no encontrada"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        sub, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        datos = self._cuerpo()
        partes = [p for p in u.path.split("/") if p]
        with db() as con:
            if partes == ["api", "rivales"]:
                nombre = str(datos.get("nombre", "")).strip()[:60]
                if not nombre:
                    return self._json({"error": "ponle un nombre al rival"}, 400)
                cur = con.execute(
                    "INSERT INTO rivales(propietario_sub,nombre,como_juega) VALUES(?,?,?)",
                    (sub, nombre, str(datos.get("como_juega", "")).strip()[:500]))
                con.commit()
                return self._json({"id": cur.lastrowid, "nombre": nombre}, 201)
            if len(partes) == 4 and partes[:2] == ["api", "rivales"] and partes[3] == "partidas":
                if not self._rival_propio(con, sub, partes[2]):
                    return self._json({"error": "rival no encontrado"}, 404)
                movimientos = datos.get("movimientos") or []
                if not isinstance(movimientos, list) or not movimientos:
                    return self._json({"error": "la partida no tiene movimientos"}, 400)
                cur = con.execute(
                    """INSERT INTO partidas(rival_id,propietario_sub,mi_color,resultado,movimientos)
                       VALUES(?,?,?,?,?)""",
                    (partes[2], sub,
                     "negras" if datos.get("mi_color") == "negras" else "blancas",
                     str(datos.get("resultado", ""))[:30],
                     json.dumps(movimientos, ensure_ascii=False)))
                con.commit()
                return self._json({"id": cur.lastrowid}, 201)
        return self._json({"error": "ruta no encontrada"}, 404)

    def do_DELETE(self):
        u = urlparse(self.path)
        sub, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        partes = [p for p in u.path.split("/") if p]
        with db() as con:
            if len(partes) == 3 and partes[:2] == ["api", "rivales"]:
                if not self._rival_propio(con, sub, partes[2]):
                    return self._json({"error": "rival no encontrado"}, 404)
                con.execute("DELETE FROM partidas WHERE rival_id=? AND propietario_sub=?", (partes[2], sub))
                con.execute("DELETE FROM rivales WHERE id=? AND propietario_sub=?", (partes[2], sub))
                con.commit()
                return self._json({"ok": True})
        return self._json({"error": "ruta no encontrada"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", "8000"))
    print(f"Aprende de tus rivales en ajedrez: http://localhost:{puerto}")
    HTTPServer(("", puerto), H).serve_forever()
