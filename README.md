# Aprende de tus rivales en ajedrez ♟️

Web para ganar a tus rivales de ajedrez aprendiendo de cómo juegan:

1. Pones a qué rival te estás enfrentando (solo su nombre); la mini IA aprende sobre esa persona con las partidas guardadas.
2. Eliges contra qué rival vas a jugar y de qué color juegas tú.
3. **Primera partida contra ese rival:** durante la partida real, mueves
   en el tablero **todas** las piezas (las tuyas y las de tu rival), así
   el bot sabe qué pieza mueve cada uno. Desde el principio la web te
   recomienda jugadas según cómo va jugando el rival en esa partida y
   las posibilidades de la posición (origen verde → destino amarillo
   con flecha y explicación breve, actualizada tras cada jugada suya);
   es solo una guía: registras lo que de verdad se jugó y el bot no
   mueve tus piezas en esa primera partida. Si el rival es nuevo, la
   recomendación sale de la posición y de esta partida, sin inventar
   su estilo. En las siguientes, la explicación de la jugada del bot
   dice por qué contra ese rival y qué posibilidades abre o evita,
   incluido el mate.
4. Al terminar por jaque mate o tablas, la web se da cuenta sola en
   cualquier modo, anuncia «¡Has ganado!» / «Has perdido» / tablas y
   guarda la partida en ese rival sin que marques el resultado a mano
   (los botones quedan para rendiciones o acuerdos). La sesión no
   caduca a la hora: tras entrar con Google una vez en cada
   dispositivo, la web crea su propia sesión firmada de **90 días**
   (cookie httpOnly) que se renueva al usarla, así que entrando de vez
   en cuando no te pedirá iniciar sesión ni en mitad de una partida ni
   al guardar. Y si alguna vez caducara justo al guardar, la partida
   queda pendiente en el navegador y se guarda sola al volver a
   iniciar sesión, una sola vez (clave de cliente idempotente en el
   servidor, sin duplicados).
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
7. El bot piensa con un **motor de búsqueda** (minimax alfa-beta con
   profundización iterativa y límite de tiempo, evaluación material y
   posicional en centipeones y búsqueda de capturas hasta cerrar el
   intercambio): no sacrifica piezas sin mate forzado o ganancia clara,
   no permite un mate evitable si hay defensa (y si es inevitable lo
   dice: «esta es la que más aguanta») y no entra en bucle repitiendo
   posiciones. Lo aprendido de cada rival —apertura principal,
   respuestas que te funcionaron y **patrones de mate** que ha dado o
   recibido (pasillo, dama apoyada, caballo…), si aprovecha el mate en
   1 y cómo se defiende cuando le amenazas mate, todo calculado
   reproduciendo sus partidas guardadas— solo desempata entre jugadas
   de evaluación parecida (±35 centipeones como máximo): nunca manda
   sobre el material ni sobre el mate. Si amenaza mate, el panel avisa
   y nombra el patrón solo si consta en sus partidas. En Aprender, el
   bot-rival imita la jugada que ese rival hizo en esa posición exacta;
   si no consta, juega con el motor sin regalar material ni mate.

8. La web **detecta el dispositivo** (móvil, tablet u ordenador, por
   pantalla táctil y tamaño, no solo por el navegador) y se adapta:
   en móvil el tablero ocupa todo el ancho útil sin deformarse ni
   scroll horizontal, botones grandes para el dedo, coronación con
   opciones grandes y, al girarlo, tablero y consejo lado a lado;
   en ordenador, tablero y panel lado a lado. El motor piensa con
   menos presupuesto de tiempo en móvil para no bloquear la pantalla.
9. El tablero tiene el **estilo de la captura que envió Ian** en los
   dos dispositivos: fondo oscuro azulado, esquinas redondeadas,
   casillas en dos tonos de azul grisáceo y piezas de dibujo animado
   redondeadas con sombra (bando claro casi blanco azulado y bando
   oscuro azul grisáceo con contorno claro), dibujadas como SVG
   propios en el código, sin imágenes externas. Las coordenadas
   a–h/1–8 y los resaltados (destinos, recomendación verde→amarilla
   de Aprender) se mantienen legibles sobre el nuevo tablero.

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
4. El token de Google dura ~1 hora y no se puede alargar, así que tras
   verificarlo la primera vez el servidor crea una **sesión propia
   larga**: cookie httpOnly firmada de 90 días, renovable al abrir/usar
   la web (renovación deslizante). En la práctica no caduca mientras
   entres al menos una vez cada 90 días; solo volverá a pedir Google
   si pasan 90 días sin entrar, borras las cookies, cambias de
   dispositivo/navegador o pulsas «Cerrar sesión» (que borra la cookie
   de verdad). El secreto de firma vive solo en el servidor: variable
   `AJEDREZ_SESSION_SECRET` en Vercel (si falta, se deriva del token
   secreto de Blob); nunca va en el repo ni en el navegador. Quien ya
   tenía un token antiguo guardado y aún válido se migra solo a la
   sesión larga al abrir la web, sin perder rivales ni partidas.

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
