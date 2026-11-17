# Fábrica de Clips

Convierte los momentos de tu partida en clips verticales listos para YouTube
Shorts, TikTok, Reels y Facebook, mientras sigues jugando.

1. OBS graba la PS5 y guarda siempre los últimos segundos (búfer de repetición).
2. Cuando pasa algo bueno pulsas **CLIP** en el celular, el atajo de OBS, o dejas
   que el auto-clip lo detecte cuando gritas o te ríes.
3. La app corta el clip en vertical, le pone subtítulos con tu voz y lo deja en
   un panel para aprobarlo, descartarlo, recortarlo y descargarlo.

Todo corre en tu Mac. No sube nada a internet ni cuesta nada.

## 1. Instalar (una sola vez)

Abre la app **Terminal** y pega estas líneas una por una:

```bash
cd ~
git clone https://github.com/angelcampos90-wq/angelcampos90.github.io.git
cd angelcampos90.github.io/fabrica-clips
bash instalar.command
```

Mientras el código siga en la rama de trabajo, la segunda línea lleva
`-b ccr-eced503b-5cq0eq` después de `git clone`.

Si el instalador dice que falta Homebrew, te muestra la línea que hay que pegar
para instalarlo; después vuelve a ejecutar `bash instalar.command`.

Al terminar verás una lista de comprobaciones. Lo normal en este punto es que
todo salga en verde menos OBS (todavía no está configurado).

## 2. Preparar la PS5 (una sola vez)

Haz esto **con la PS5 conectada directo a la tele**, antes de poner la capturadora:

1. Ajustes → Sistema → HDMI → desactiva **Activar HDCP**. Sin esto la
   capturadora muestra la pantalla en negro. (Netflix y similares no abren con
   HDCP apagado; se vuelve a activar cuando quieras usarlos.)
2. Ajustes → Pantalla y vídeo → Salida de vídeo → **Resolución: 1080p**.
3. En la misma pantalla: **HDR: desactivado** y **VRR: desactivado**.

Tu capturadora graba a 1080p y 60 cuadros, así que con la PS5 en 1080p la tele
y la grabación van igual de fluidas.

Cables: PS5 → entrada HDMI de la capturadora; salida HDMI de la capturadora →
tele; USB de la capturadora → Mac. Si el cable USB es del tipo ancho (USB-A),
necesitas un adaptador a USB-C para la MacBook.

## 3. Preparar OBS (una sola vez)

Los nombres en inglés van entre paréntesis por si tu OBS no está en español.

**Imagen y sonido del juego**

1. En Fuentes pulsa **+** → Dispositivo de captura de vídeo (*Video Capture
   Device*) → elige la capturadora → 1920x1080, 60 fps.
2. Pulsa **+** otra vez → Captura de entrada de audio (*Audio Input Capture*) →
   elige la capturadora. En Mac el sonido del juego no entra solo con el vídeo.
3. Ajustes → Audio → Mic/Auxiliar: el micrófono del MacBook (o el que uses).
4. Ajustes → Vídeo: resolución base y de salida 1920x1080, 60 fps.

**Grabación y búfer de repetición**

5. Ajustes → Salida → Modo de salida: **Avanzado**.
6. Pestaña Grabación: codificador *Apple VT H264 Hardware Encoder*, tasa de bits
   20000 Kbps, y marca las **pistas de audio 1 y 2**.
7. Pestaña Búfer de repetición (*Replay Buffer*): actívalo, 60 segundos.
8. Menú Editar → Propiedades avanzadas de audio: deja el **micrófono en las
   pistas 1 y 2** y el **audio de la capturadora solo en la pista 1**. Así la
   pista 2 lleva solo tu voz y los subtítulos no se confunden con el juego.

**Conexión con la app**

9. Herramientas → Ajustes del servidor WebSocket → activa el servidor. Pulsa
   «Mostrar información de conexión» y copia la contraseña.
10. Ajustes → Atajos → **Guardar repetición** (*Save Replay*): asígnale una tecla.

**Directo a YouTube (cuando quieras emitir)**

11. Ajustes → Emisión → YouTube → Conectar cuenta.
12. Pestaña Emisión de Salida: usa como tasa de bits la mitad de tu velocidad de
    subida. Con menos de 12 Mbps de subida, activa «Reescalar salida» a 1280x720
    y usa 4500 Kbps. La grabación y los clips siguen saliendo en 1080p.

## 4. Cada vez que juegues

1. Abre OBS.
2. En Terminal: `cd ~/angelcampos90.github.io/fabrica-clips && bash iniciar.command`
   Se abre el panel en `http://localhost:8765`.
3. La primera vez: Ajustes del panel → pega la contraseña del WebSocket → Guardar.
   Arriba debe decir **OBS conectado**.
4. En el panel, «Abrir en el celular» muestra un código QR. Escanéalo: el
   celular queda como botonera y pantalla de revisión (misma red wifi).
5. Pulsa **CLIP** una vez para encender el búfer de repetición. Desde ahí, cada
   pulsación guarda los últimos 60 segundos.

Cada clip aparece en «Por revisar» en menos de un minuto. Ahí puedes:

- cambiar el título,
- **Aprobar** (se copia a `Películas/FabricaClips/aprobados`) o **Descartar**,
- **Ajustar encuadre o recortar**: elige cuánto del juego se ve y los segundos
  de inicio y fin, y pulsa «Volver a generar»,
- **Descargar** al celular y **Copiar título** con los hashtags.

**Auto-clip:** en Ajustes del panel elige tu micrófono, activa el auto-clip y
mueve la sensibilidad viendo la barra de nivel mientras hablas normal y
mientras gritas. La marca amarilla debe quedar por encima de tu voz normal.

**Audífonos:** si el sonido de la tele entra al micrófono, el juego se oye dos
veces y los subtítulos empeoran. Usa audífonos conectados a la tele o baja el
volumen.

## 5. Publicar

Por ahora se sube a mano desde el celular: descarga el clip aprobado, ábrelo en
la app de YouTube, TikTok, Instagram o Facebook y pega el título copiado. Cada
plataforma tiene su propio programador gratuito si quieres dejar varios listos.

## Si algo falla

| Síntoma | Qué revisar |
|---|---|
| Pantalla negra en OBS | HDCP apagado en la PS5; PS5 en 1080p sin HDR |
| «OBS sin conexión» | OBS abierto, servidor WebSocket activado y contraseña pegada en el panel |
| «Replay apagado» | Paso 7; luego pulsa CLIP una vez |
| El clip no trae subtítulos | La primera vez descarga el modelo (unos 460 MB): necesita internet |
| Los subtítulos escriben lo que dice el juego | Paso 8 (pistas de audio) y usar audífonos |
| No se oye el juego en el clip | Paso 2 de OBS (Captura de entrada de audio) |
| El celular no abre el panel | Mismo wifi que la Mac; vuelve a escanear el QR |

`bash iniciar.command` no arranca o quieres un diagnóstico:
`.venv/bin/python -m fabrica revisar`

Para convertir un vídeo suelto sin OBS:
`.venv/bin/python -m fabrica procesar ~/Movies/mi-video.mkv`

## Espacio en disco

Cada replay original de 60 segundos ocupa unos 150 MB en la carpeta de OBS y la
app no los borra. «Vaciar descartados» elimina solo los clips generados. Borra
los replays viejos de la carpeta de OBS cuando ya no los necesites.

## Para desarrollo

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests
```

Las pruebas usan vídeo sintético y un OBS simulado; necesitan ffmpeg.

## Créditos

Subtítulos con la fuente Anton (SIL Open Font License, ver
`fabrica/fonts/OFL.txt`). Transcripción con faster-whisper; control de OBS con
obsws-python.
