"""Aprende de tus rivales en ajedrez: Python + SQLite / Vercel Blob.
Ejecutar: python3 app.py -> http://localhost:8000

Guardas perfiles de rivales y las partidas que juegas contra cada uno
(moviendo tú todas las piezas en el tablero, como en la partida real).
El bot aprende de las partidas guardadas de ese rival y te sugiere
movimientos para vencerle.

Almacenamiento permanente: en Vercel, si hay un Blob conectado
(BLOB_READ_WRITE_TOKEN), usuarios/rivales/partidas se guardan en un
blob JSON privado (ajedrez/datos.json) y sobreviven a recargas,
reinicios y despliegues. Sin Blob (en tu ordenador con python3 app.py)
se usa SQLite local (ajedrez.db), como antes. Ojo: en Vercel sin Blob
el SQLite vive en /tmp y es temporal: por eso el rival «se iba» al
recargar.

Inicio de sesión con Google obligatorio en la web publicada: al entrar
sale primero la ventana de iniciar sesión y sin sesión no se puede hacer
nada. Con GOOGLE_CLIENT_ID configurada, la API rechaza (401) cualquier
petición sin token válido y los rivales/partidas quedan ligados a tu
cuenta de Google. Solo en local (python3 app.py en localhost sin esa
variable) hay modo de un usuario para poder probarlo.
"""
import hashlib, json, os, sqlite3, time, urllib.request
from collections import Counter
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, urlencode

BASE = Path(__file__).parent
DB = Path(os.environ.get("AJEDREZ_DB", BASE / "ajedrez.db"))
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()

# Almacenamiento permanente en Vercel Blob si está conectado; si no, SQLite local.
BLOB_ACTIVO = bool(os.environ.get("BLOB_READ_WRITE_TOKEN") or os.environ.get("BLOB_STORE_ID"))
BLOB_RUTA = "ajedrez/datos.json"
# El almacén de este proyecto es privado; si algún día se conecta uno
# público, se puede cambiar con AJEDREZ_BLOB_ACCESS=public.
BLOB_ACCESS = os.environ.get("AJEDREZ_BLOB_ACCESS", "private").strip() or "private"


def _blob():
    from vercel.blob import sync as blob
    return blob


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
      clave_cliente TEXT DEFAULT '',
      creado TEXT DEFAULT CURRENT_TIMESTAMP)""")
    columnas = {r[1] for r in con.execute("PRAGMA table_info(partidas)")}
    if "clave_cliente" not in columnas:
        con.execute("ALTER TABLE partidas ADD COLUMN clave_cliente TEXT DEFAULT ''")
    return con


def _datos_vacios():
    return {"usuarios": {}, "rivales": [], "partidas": [],
            "siguiente_rival_id": 1, "siguiente_partida_id": 1}


def cargar_datos():
    """Todo el estado: {usuarios, rivales, partidas, siguientes ids}."""
    if BLOB_ACTIVO:
        try:
            r = _blob().get_blob(BLOB_RUTA, access=BLOB_ACCESS)
            datos = json.loads(r.body.decode())
            base = _datos_vacios()
            base.update(datos)
            return base
        except Exception:
            return _datos_vacios()
    datos = _datos_vacios()
    with db() as con:
        for r in con.execute("SELECT * FROM usuarios"):
            datos["usuarios"][r["sub"]] = {"nombre": r["nombre"], "foto": r["foto"]}
        datos["rivales"] = [dict(r) for r in con.execute("SELECT * FROM rivales ORDER BY id")]
        for r in con.execute("SELECT * FROM partidas ORDER BY id"):
            p = dict(r)
            try:
                p["movimientos"] = json.loads(p["movimientos"] or "[]")
            except Exception:
                p["movimientos"] = []
            datos["partidas"].append(p)
    if datos["rivales"]:
        datos["siguiente_rival_id"] = max(r["id"] for r in datos["rivales"]) + 1
    if datos["partidas"]:
        datos["siguiente_partida_id"] = max(p["id"] for p in datos["partidas"]) + 1
    return datos


def guardar_datos(datos):
    if BLOB_ACTIVO:
        _blob().put_blob(BLOB_RUTA, json.dumps(datos, ensure_ascii=False).encode(),
                         access=BLOB_ACCESS, allow_overwrite=True,
                         content_type="application/json", cache_control_max_age=0)
        return
    with db() as con:
        con.execute("DELETE FROM partidas")
        con.execute("DELETE FROM rivales")
        con.execute("DELETE FROM usuarios")
        for sub, u in datos["usuarios"].items():
            con.execute("INSERT INTO usuarios(sub,nombre,foto) VALUES(?,?,?)",
                        (sub, u.get("nombre", ""), u.get("foto", "")))
        for r in datos["rivales"]:
            con.execute("INSERT INTO rivales(id,propietario_sub,nombre,como_juega,creado) VALUES(?,?,?,?,?)",
                        (r["id"], r["propietario_sub"], r["nombre"],
                         r.get("como_juega", ""), r.get("creado") or _ahora()))
        for p in datos["partidas"]:
            con.execute("""INSERT INTO partidas(id,rival_id,propietario_sub,mi_color,resultado,movimientos,clave_cliente,creado)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (p["id"], p["rival_id"], p["propietario_sub"], p.get("mi_color", "blancas"),
                         p.get("resultado", ""), json.dumps(p.get("movimientos", []), ensure_ascii=False),
                         p.get("clave_cliente", ""), p.get("creado") or _ahora()))
        con.commit()


def _ahora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _clave_cuenta(sub):
    """La cuenta se guarda como huella, no como identificador en claro."""
    return hashlib.sha256(sub.encode()).hexdigest() if sub != "local" else "local"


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
    """Devuelve (clave_cuenta, usuario, error). En local sin Google, 'local'."""
    usuario = usuario_google(cabeceras)
    if usuario is None:
        return "local", None, None
    if usuario is False:
        return None, None, "inicia sesión con Google"
    return _clave_cuenta(usuario["sub"]), usuario, None


def _registrar_usuario(datos, clave, usuario):
    if usuario:
        datos["usuarios"][clave] = {"nombre": usuario["nombre"], "foto": usuario["foto"]}


def _apertura_rival(partida):
    """Primeras 3 jugadas del rival en una partida (su entrada)."""
    color_rival = "negras" if partida["mi_color"] == "blancas" else "blancas"
    return [m.get("notacion", "") for m in partida["movimientos"]
            if m.get("color") == color_rival][:3]


def perfil_aperturas(partidas):
    """Apertura/entrada principal del rival, por color, desde sus partidas.

    Se calcula al momento desde las partidas guardadas (no se guarda nada
    nuevo), así que se actualiza solo con cada partida que se guarda y
    los datos existentes en el Blob/SQLite no se tocan. Solo se da por
    aprendida si la misma entrada se repite en 2+ partidas de ese color;
    si no, «aún aprendiendo» en vez de inventar.
    """
    perfil = {}
    for color_rival in ("blancas", "negras"):
        de_este_color = [p for p in partidas
                         if ("negras" if p["mi_color"] == "blancas" else "blancas") == color_rival]
        conteo = {}
        for partida in de_este_color:
            jugadas = tuple(_apertura_rival(partida))
            if not jugadas:
                continue
            e = conteo.setdefault(jugadas, {"jugadas": list(jugadas), "veces": 0,
                                            "resultados": Counter()})
            e["veces"] += 1
            e["resultados"][partida["resultado"] or "sin terminar"] += 1
        principal = None
        if conteo:
            mejor = max(conteo.values(),
                        key=lambda e: (e["veces"],
                                       e["resultados"].get("gane", 0) - e["resultados"].get("perdi", 0),
                                       e["jugadas"]))
            principal = {"jugadas": mejor["jugadas"], "veces": mejor["veces"],
                         "de": len(de_este_color),
                         "resultados": dict(mejor["resultados"])}
        perfil[color_rival] = {
            "color_rival": color_rival,
            "partidas": len(de_este_color),
            "suficiente": bool(principal and principal["veces"] >= 2),
            "principal": principal,
        }
    return perfil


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
        "aperturas_por_color": perfil_aperturas(partidas),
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

    @staticmethod
    def _rival_propio(datos, clave, rival_id):
        for r in datos["rivales"]:
            if str(r["id"]) == str(rival_id) and r["propietario_sub"] == clave:
                return r
        return None

    @staticmethod
    def _partidas_de(datos, clave, rival_id):
        return [p for p in datos["partidas"]
                if str(p["rival_id"]) == str(rival_id) and p["propietario_sub"] == clave]

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/config":
            return self._json({"google_client_id": GOOGLE_CLIENT_ID or None,
                               "almacenamiento": "blob" if BLOB_ACTIVO else "sqlite"})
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
        clave, _usuario, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        partes = [p for p in u.path.split("/") if p]
        datos = cargar_datos()
        if partes == ["api", "rivales"]:
            rivales = []
            for r in sorted((r for r in datos["rivales"] if r["propietario_sub"] == clave),
                            key=lambda r: -r["id"]):
                partidas_r = self._partidas_de(datos, clave, r["id"])
                rivales.append({**r, "num_partidas": len(partidas_r),
                                "aperturas": perfil_aperturas(partidas_r)})
            return self._json(rivales)
        if len(partes) == 4 and partes[:2] == ["api", "rivales"] and partes[3] in ("partidas", "consejo"):
            rival = self._rival_propio(datos, clave, partes[2])
            if not rival:
                return self._json({"error": "rival no encontrado"}, 404)
            partidas = sorted(self._partidas_de(datos, clave, partes[2]),
                              key=lambda p: -p["id"])
            if partes[3] == "partidas":
                return self._json(partidas)
            return self._json({"rival": rival, "estadisticas": estadisticas(partidas)})
        return self._json({"error": "ruta no encontrada"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        clave, usuario, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        datos_post = self._cuerpo()
        partes = [p for p in u.path.split("/") if p]
        datos = cargar_datos()
        if partes == ["api", "rivales"]:
            nombre = str(datos_post.get("nombre", "")).strip()[:60]
            if not nombre:
                return self._json({"error": "ponle un nombre al rival"}, 400)
            _registrar_usuario(datos, clave, usuario)
            rival = {"id": datos["siguiente_rival_id"], "propietario_sub": clave,
                     "nombre": nombre,
                     "como_juega": str(datos_post.get("como_juega", "")).strip()[:500],
                     "creado": _ahora()}
            datos["siguiente_rival_id"] += 1
            datos["rivales"].append(rival)
            guardar_datos(datos)
            return self._json({"id": rival["id"], "nombre": nombre}, 201)
        if len(partes) == 4 and partes[:2] == ["api", "rivales"] and partes[3] == "partidas":
            rival = self._rival_propio(datos, clave, partes[2])
            if not rival:
                return self._json({"error": "rival no encontrado"}, 404)
            movimientos = datos_post.get("movimientos") or []
            if not isinstance(movimientos, list) or not movimientos:
                return self._json({"error": "la partida no tiene movimientos"}, 400)
            # Idempotencia: si la sesión caducó al guardar y el navegador
            # reintenta la misma partida pendiente (misma clave_cliente),
            # se devuelve la ya guardada en vez de duplicarla.
            clave_cliente = str(datos_post.get("clave_cliente", ""))[:500]
            if clave_cliente:
                for p in datos["partidas"]:
                    if (p.get("clave_cliente") == clave_cliente
                            and str(p["rival_id"]) == str(rival["id"])
                            and p["propietario_sub"] == clave):
                        return self._json({"id": p["id"], "duplicada": True}, 200)
            _registrar_usuario(datos, clave, usuario)
            partida = {"id": datos["siguiente_partida_id"], "rival_id": rival["id"],
                       "propietario_sub": clave,
                       "mi_color": "negras" if datos_post.get("mi_color") == "negras" else "blancas",
                       "resultado": str(datos_post.get("resultado", ""))[:30],
                       "movimientos": movimientos, "clave_cliente": clave_cliente,
                       "creado": _ahora()}
            datos["siguiente_partida_id"] += 1
            datos["partidas"].append(partida)
            guardar_datos(datos)
            return self._json({"id": partida["id"]}, 201)
        return self._json({"error": "ruta no encontrada"}, 404)

    def do_DELETE(self):
        u = urlparse(self.path)
        clave, _usuario, error = propietario(self.headers)
        if error:
            return self._json({"error": error}, 401)
        partes = [p for p in u.path.split("/") if p]
        datos = cargar_datos()
        if len(partes) == 3 and partes[:2] == ["api", "rivales"]:
            rival = self._rival_propio(datos, clave, partes[2])
            if not rival:
                return self._json({"error": "rival no encontrado"}, 404)
            datos["partidas"] = [p for p in datos["partidas"]
                                 if not (str(p["rival_id"]) == str(partes[2])
                                         and p["propietario_sub"] == clave)]
            datos["rivales"] = [r for r in datos["rivales"] if r["id"] != rival["id"]]
            guardar_datos(datos)
            return self._json({"ok": True})
        return self._json({"error": "ruta no encontrada"}, 404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", "8000"))
    print(f"Aprende de tus rivales en ajedrez: http://localhost:{puerto}")
    HTTPServer(("", puerto), H).serve_forever()
