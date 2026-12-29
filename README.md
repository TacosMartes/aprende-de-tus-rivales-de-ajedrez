# Aprende de tus rivales en ajedrez ♟️

Web para ganar a tus rivales de ajedrez aprendiendo de cómo juegan:

1. Pones a qué rival te estás enfrentando (solo su nombre); la mini IA aprende sobre esa persona con las partidas guardadas.
2. Eliges contra qué rival vas a jugar y de qué color juegas tú.
3. **Primera partida contra ese rival:** durante la partida real, mueves
   en el tablero **todas** las piezas (las tuyas y las de tu rival), así
   el bot sabe qué pieza mueve cada uno.
4. Al terminar guardas el resultado: la partida queda guardada en ese rival.
5. **En las siguientes partidas** (aunque recargues la página, porque el
   modo sale de las partidas guardadas en tu cuenta) tú mueves solo las
   piezas de tu rival, tal como las juega él en la partida real, y **el
   bot mueve automáticamente tus piezas** buscando la mejor jugada para
   vencerle: aprende de las partidas guardadas contra ese rival (qué
   respuestas ya te hicieron ganar o perder y qué jugadas te han
   funcionado contra él), mira la respuesta inmediata del rival para no
   dejar piezas valiosas colgadas ni permitir mate, penaliza las jugadas
   que ya le hicieron perder contra ese rival y explica por qué mueve eso. También aprende la
   **apertura/entrada principal de cada rival** (con blancas y con negras,
   calculada desde sus partidas guardadas, así que se actualiza sola con
   cada partida nueva): la muestra en la ficha del rival y al empezar la
   partida, y la anticipa preparando la respuesta que mejor te ha ido
   contra esa entrada. Si una entrada aún no se ha repetido, dice que
   sigue aprendiendo su apertura en vez de inventarla.
6. **🎓 Modo Aprender:** en la ficha de un rival, el botón «Aprender»
   abre un entrenamiento contra él: eliges tu color, el bot juega como
   si fuera ese rival (imita su apertura principal y sus respuestas
   habituales según las partidas guardadas; si aún tiene pocas, juega
   de forma genérica razonable y lo avisa) y tú mueves tus piezas. En
   tu turno te marca en el tablero la jugada recomendada (casilla verde
   → casilla amarilla) y te explica por qué; puedes seguirla o mover
   otra cosa, y al mover el bot-rival responde y marca la siguiente.
   El entrenamiento **no se guarda** como partida real, así que no
   contamina el aprendizaje sobre ese rival.
7. El bot **no se queda en bucle ni sacrifica sin motivo** (ni en
   Aprender ni cuando mueve tus piezas): penaliza repetir posiciones,
   vaivenes de la misma pieza entre dos casillas y jaques inútiles
   repetidos, y busca variar de plan y progresar: traer otra pieza,
   avanzar peones, cambiar de flanco, recortar el espacio/escapadas
   del rey rival y empujarle al borde, y acercar tu rey en los
   finales. No regala material si no hay mate, ganancia clara o
   coronación a cambio; ante una jugada segura parecida, elige la
   segura. En Aprender, el bot-rival tampoco se limita a defenderse:
   ataca, captura lo que dejes colgado y da jaques útiles, sin regalar
   piezas. En finales con pocas piezas busca varias jugadas por
   delante, así en un final de dama contra rey encierra al rey y llega
   al mate en vez de repetir jaques adelante/atrás. También
   **defiende el mate**: si el rival amenaza jaque mate en la
   siguiente, el panel avisa y la jugada recomendada (o la que el bot
   juega con tus piezas) es la defensa —salir del jaque, bloquear,
   capturar al atacante, defender la casilla de mate o crear una
   casilla de escape—; descarta jugadas que permitan mate en 1 o mate
   forzado en 2 si hay alternativa, y si el mate parece inevitable lo
   dice («esta es la que más aguanta») en vez de recomendar como si
   nada.

## Tecnología

- **Python** (solo biblioteca estándar) como lenguaje principal: `app.py`
- **Almacenamiento permanente**: en Vercel, un **Blob privado**
  (`ajedrez/datos.json`) con usuarios, rivales y partidas; en tu
  ordenador, **SQLite** (`ajedrez.db`) con las mismas tablas
  relacionadas por el rival y por la cuenta.
- **HTML/CSS/JavaScript** para el tablero (`index.html`), con movimientos
  legales, jaque, enroque, captura al paso y coronación con selector de pieza (reina, torre, alfil o caballo; el bot elige la suya) y sin movimiento extra al coronar.

## Ejecutarlo en tu ordenador

```bash
python3 app.py
```

Y abre http://localhost:8000

Sin configurar nada más funciona en **modo local**: tus rivales y partidas
se guardan en el archivo `ajedrez.db` de esta carpeta.

## Inicio de sesión con Google (varios dispositivos)

Para que tus rivales queden guardados en tu cuenta de Google y puedas
usarlos desde el móvil y el ordenador:

1. Crea un cliente OAuth web en Google Cloud Console
   (https://console.cloud.google.com/apis/credentials) y pon como origen
   autorizado la dirección de tu web (por ejemplo
   `https://tu-web.vercel.app` y, para probar en local,
   `http://localhost:8000`).
2. Pon el ID de ese cliente en la variable de entorno `GOOGLE_CLIENT_ID`
   (en Vercel: Settings → Environment Variables) y vuelve a desplegar.
3. La web lo lee desde `/api/config` y muestra primero la ventana de
   iniciar sesión con Google: sin sesión no se puede entrar ni usarla.
   (Solo en local, en localhost sin `GOOGLE_CLIENT_ID`, hay modo de un
   usuario para probarlo con `python3 app.py`.)
   Cada rival y partida queda ligado a tu cuenta.

## Publicarla en Vercel

Importa este repositorio en Vercel (https://vercel.com/new) y despliega.
`vercel.json` y `api/index.py` ya están preparados.

Para que los rivales y partidas **no se pierdan al recargar**, el
proyecto necesita un almacén **Blob** conectado (en Vercel: tu proyecto
→ **Storage** → **Create Database** → **Blob**, acceso privado, y
conectarlo al proyecto). Al conectarlo, Vercel añade solo la variable
`BLOB_READ_WRITE_TOKEN` y la web guarda ahí los datos de forma
permanente. Sin Blob, en Vercel el SQLite vive en `/tmp`, es temporal
y el rival desaparece al recargar o redesplegar.
