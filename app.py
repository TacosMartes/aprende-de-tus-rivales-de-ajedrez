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
nada. El token de Google dura ~1 hora, así que tras verificarlo una vez
la web crea su propia sesión larga firmada (cookie httpOnly de 90 días,
renovable al usarla): en la práctica no caduca mientras entres de vez en
cuando y nunca te pide iniciar sesión en mitad de una partida. Con
GOOGLE_CLIENT_ID configurada, la API rechaza (401) cualquier petición
sin sesión válida y los rivales/partidas quedan ligados a tu cuenta de
Google. Solo en local (python3 app.py en localhost sin esa variable)
hay modo de un usuario para poder probarlo.
"""
import base64, hashlib, hmac, json, os, secrets, sqlite3, time, urllib.request
from collections import Counter
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, urlencode, unquote

BASE = Path(__file__).parent
DB = Path(os.environ.get("AJEDREZ_DB", BASE / "ajedrez.db"))
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()

# Almacenamiento permanente en Vercel Blob si está conectado; si no, SQLite local.
BLOB_ACTIVO = bool(os.environ.get("BLOB_READ_WRITE_TOKEN") or os.environ.get("BLOB_STORE_ID"))
BLOB_RUTA = "ajedrez/datos.json"
# El almacén de este proyecto es privado; si algún día se conecta uno
# público, se puede cambiar con AJEDREZ_BLOB_ACCESS=public.
BLOB_ACCESS = os.environ.get("AJEDREZ_BLOB_ACCESS", "private").strip() or "private"

# Sesión propia larga: el token de Google caduca a la hora, así que tras
# verificarlo una vez se firma una cookie httpOnly de 90 días que se
# renueva al usar la web. El secreto vive solo en el servidor (variable
# de entorno en Vercel; como respaldo se deriva del token de Blob, que
# también es secreto del servidor, nunca del repo ni del navegador).
SESION_DIAS = 90
SESION_COOKIE = "ajedrez_sesion"
_SECRETO_EFIMERO = secrets.token_bytes(32)


def _secreto_sesion():
    secreto = (os.environ.get("AJEDREZ_SESSION_SECRET")
               or os.environ.get("SESSION_SECRET") or "").strip()
    if secreto:
        return secreto.encode()
    blob = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    if blob:
        return hashlib.sha256(("ajedrez-sesion:" + blob).encode()).digest()
    return _SECRETO_EFIMERO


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


def _b64url(datos):
    return base64.urlsafe_b64encode(datos).decode().rstrip("=")


def _des_b64url(texto):
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def crear_token_sesion(clave, usuario):
    ahora = int(time.time())
    carga = {"v": 1, "clave": clave,
             "nombre": (usuario or {}).get("nombre", ""),
             "foto": (usuario or {}).get("foto", ""),
             "iat": ahora, "exp": ahora + SESION_DIAS * 86400,
             "jti": secrets.token_hex(16)}
    cuerpo = _b64url(json.dumps(carga, ensure_ascii=False,
                                separators=(",", ":")).encode())
    firma = hmac.new(_secreto_sesion(), cuerpo.encode(),
                     hashlib.sha256).digest()
    return cuerpo + "." + _b64url(firma), carga


def verificar_token_sesion(token):
    """Carga de la sesión si la firma es válida y no ha caducado."""
    try:
        cuerpo, firma = token.split(".", 1)
        esperada = hmac.new(_secreto_sesion(), cuerpo.encode(),
                            hashlib.sha256).digest()
        if not hmac.compare_digest(_des_b64url(firma), esperada):
            return None
        carga = json.loads(_des_b64url(cuerpo).decode())
    except Exception:
        return None
    if carga.get("v") != 1 or not carga.get("clave"):
        return None
    try:
        if int(carga.get("exp", 0)) <= time.time():
            return None
    except (TypeError, ValueError):
        return None
    return carga


def sesion_de_cookie(cabeceras):
    for parte in (cabeceras.get("Cookie", "") or "").split(";"):
        nombre, _, valor = parte.strip().partition("=")
        if nombre == SESION_COOKIE and valor:
            return verificar_token_sesion(unquote(valor))
    return None


def propietario(cabeceras, manejador=None):
    """Devuelve (clave_cuenta, usuario, error). En local sin Google, 'local'.

    Primero la sesión larga propia (cookie firmada); el token de Google
    de 1 hora solo hace falta la primera vez o como migración de una
    sesión antigua guardada en el navegador.
    """
    if not GOOGLE_CLIENT_ID:
        return "local", None, None
    carga = sesion_de_cookie(cabeceras)
    if carga:
        if manejador is not None:
            manejador._carga_sesion = carga
        return carga["clave"], {"nombre": carga.get("nombre", ""),
                                "foto": carga.get("foto", "")}, None
    usuario = usuario_google(cabeceras)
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
    _carga_sesion = None
    _cookie_sesion = None

    def _es_https(self):
        proto = (self.headers.get("X-Forwarded-Proto", "") or "").split(",")[0].strip()
        if proto:
            return proto == "https"
        host = (self.headers.get("Host", "") or "").split(":")[0]
        return host not in ("localhost", "127.0.0.1", "")

    def _poner_cookie_sesion(self, clave, usuario):
        token, carga = crear_token_sesion(clave, usuario)
        partes = [f"{SESION_COOKIE}={token}", "Path=/", "HttpOnly",
                  "SameSite=Lax", f"Max-Age={SESION_DIAS * 86400}"]
        if self._es_https():
            partes.append("Secure")
        self._cookie_sesion = "; ".join(partes)
        self._carga_sesion = carga
        return carga

    def _borrar_cookie_sesion(self):
        partes = [f"{SESION_COOKIE}=", "Path=/", "HttpOnly",
                  "SameSite=Lax", "Max-Age=0"]
        if self._es_https():
            partes.append("Secure")
        self._cookie_sesion = "; ".join(partes)
        self._carga_sesion = None

    def _renovar_sesion_si_toca(self):
        """Renovación deslizante: si quedan menos de 60 días, otros 90."""
        carga = getattr(self, "_carga_sesion", None)
        if carga and not self._cookie_sesion:
            if int(carga.get("exp", 0)) - time.time() < 60 * 86400:
                self._poner_cookie_sesion(
                    carga["clave"],
                    {"nombre": carga.get("nombre", ""),
                     "foto": carga.get("foto", "")})

    def _origen_valido(self):
        """Con cookie, un POST de otra web no debe poder guardar/borrar."""
        origen = self.headers.get("Origin", "")
        if not origen:
            return True
        return urlparse(origen).netloc == self.headers.get("Host", "")

    def _json(self, obj, code=200):
        self._renovar_sesion_si_toca()
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        if self._cookie_sesion:
            self.send_header("Set-Cookie", self._cookie_sesion)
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
                               "sesion_dias": SESION_DIAS,
                               "almacenamiento": "blob" if BLOB_ACTIVO else "sqlite"})
        if u.path == "/api/sesion":
            if not GOOGLE_CLIENT_ID:
                return self._json({"sesion": True, "local": True})
            clave, usuario, error = propietario(self.headers, self)
            if error:
                return self._json({"sesion": False, "error": error}, 401)
            # Al abrir la web se renueva: otros 90 días desde hoy, así
            # entrando de vez en cuando la sesión no caduca en la práctica.
            carga = self._poner_cookie_sesion(clave, usuario)
            return self._json({"sesion": True, "nombre": usuario.get("nombre", ""),
                               "sesion_dias": SESION_DIAS,
                               "caduca": carga["exp"]})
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
        clave, _usuario, error = propietario(self.headers, self)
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
        if u.path == "/api/sesion/cerrar":
            self._borrar_cookie_sesion()
            return self._json({"ok": True, "sesion": False})
        if u.path == "/api/sesion":
            if not GOOGLE_CLIENT_ID:
                return self._json({"sesion": True, "local": True})
            datos_post = self._cuerpo()
            credencial = str(datos_post.get("credential", "") or "")
            cabeceras = self.headers
            if credencial:
                cabeceras = {"Authorization": "Bearer " + credencial}
            usuario = usuario_google(cabeceras)
            if not usuario:
                return self._json({"sesion": False,
                                   "error": "inicia sesión con Google"}, 401)
            clave = _clave_cuenta(usuario["sub"])
            carga = self._poner_cookie_sesion(clave, usuario)
            return self._json({"sesion": True, "nombre": usuario.get("nombre", ""),
                               "sesion_dias": SESION_DIAS,
                               "caduca": carga["exp"]})
        if sesion_de_cookie(self.headers) and not self._origen_valido():
            return self._json({"error": "origen no válido"}, 403)
        clave, usuario, error = propietario(self.headers, self)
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
        if sesion_de_cookie(self.headers) and not self._origen_valido():
            return self._json({"error": "origen no válido"}, 403)
        clave, _usuario, error = propietario(self.headers, self)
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
