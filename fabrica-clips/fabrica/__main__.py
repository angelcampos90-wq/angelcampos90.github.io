"""Línea de comandos: iniciar el panel, procesar un archivo o revisar la instalación."""
from __future__ import annotations

import argparse
import os
import shutil
import sys

from . import __version__


def cmd_iniciar(_args) -> int:
    from .server import App, make_server

    app = App()
    try:
        server = make_server(app)
    except OSError as exc:
        print(f"No pude abrir el panel (¿ya está abierto en otra ventana?): {exc}")
        return 1
    app.start()
    port = app.config.get("panel", "port")
    print(f"\nFábrica de Clips {__version__} lista.")
    print(f"  En esta Mac:    http://localhost:{port}")
    phone = app.phone_url()
    if phone:
        print(f"  En el celular:  {phone}   (misma red wifi)")
    print(f"  Clips en:       {app.config.output_dir()}")
    print("\nDeja esta ventana abierta mientras juegas. Ctrl+C para salir.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando…")
    finally:
        app.obs.stop()
        server.server_close()
    return 0


def cmd_procesar(args) -> int:
    from .config import Config
    from .store import ClipStore
    from .worker import Worker

    source = os.path.abspath(os.path.expanduser(args.archivo))
    if not os.path.exists(source):
        print(f"No existe el archivo: {source}")
        return 1
    config = Config()
    if args.sin_subtitulos:
        config.data["captions"] = False
    store = ClipStore(config.output_dir())
    worker = Worker(config, store)
    clip = store.create(source, zoom=float(args.zoom or config.get("zoom")))
    print("Procesando… (la primera vez descarga el modelo de subtítulos)")
    try:
        result = worker.process(clip["id"])
    except Exception as exc:
        store.update(clip["id"], status="error", error=str(exc)[:500])
        print(f"Error: {exc}")
        return 1
    if result["warning"]:
        print("Aviso:", result["warning"])
    print("Listo:", worker.video_path(clip["id"]))
    if result["text"]:
        print("Texto:", result["text"])
    return 0


def cmd_revisar(_args) -> int:
    from . import captions, media
    from .config import Config

    problems = 0

    def line(ok, text, hint=""):
        nonlocal problems
        mark = "✅" if ok else ("⚠️ " if ok is None else "❌")
        print(f"{mark} {text}")
        if hint and not ok:
            print(f"     → {hint}")
        if ok is False:
            problems += 1

    print(f"Fábrica de Clips {__version__} · Python {sys.version.split()[0]}\n")
    try:
        media.tool("ffmpeg"), media.tool("ffprobe")
        names = media.encoders()
        if "h264_videotoolbox" in names:
            line(True, "ffmpeg con codificador por hardware de Apple")
        elif "libx264" in names:
            line(True, "ffmpeg con libx264 (sin aceleración por hardware)")
        else:
            line(False, "ffmpeg sin codificador H.264", "brew reinstall ffmpeg")
    except media.MediaError as exc:
        line(False, str(exc))

    try:
        import PIL  # noqa: F401

        line(captions.FONT_PATHS[0].exists(), "Pillow y fuente de subtítulos",
             "Falta fabrica/fonts/Anton-Regular.ttf")
    except ImportError:
        line(False, "Falta Pillow", "Ejecuta instalar.command")

    try:
        import faster_whisper  # noqa: F401

        line(True, "Whisper instalado (el modelo se descarga en el primer clip)")
    except ImportError:
        line(False, "Falta faster-whisper", "Ejecuta instalar.command")

    config = Config()
    output = config.output_dir()
    free_gb = shutil.disk_usage(output).free / 1e9
    line(True if free_gb >= 20 else None, f"Carpeta de clips: {output} ({free_gb:.0f} GB libres)",
         "Queda poco espacio: cada hora de grabación ocupa 10–20 GB.")

    from .obs import ObsLink

    link = ObsLink(config)
    link._connect()
    if link.connected:
        line(True, "OBS conectado")
        line(True if link.replay_active else None,
             "Búfer de repetición " + ("activo" if link.replay_active else "apagado"),
             "En OBS: Ajustes → Salida → Búfer de repetición → Activar, y luego "
             "«Iniciar búfer de repetición».")
        if link.record_dir:
            line(True, f"OBS guarda en: {link.record_dir}")
        link.stop()
    else:
        line(None, "OBS no conectado", link.error)

    print("\nTodo listo." if not problems else f"\nHay {problems} problema(s) por resolver.")
    return 1 if problems else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fabrica", description="Fábrica de Clips: replays de OBS → clips verticales."
    )
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("iniciar", help="Abre el panel (por defecto)")
    procesar = sub.add_parser("procesar", help="Convierte un video en clip vertical")
    procesar.add_argument("archivo")
    procesar.add_argument("--zoom", type=float, help="1.0 = todo el ancho; 3.16 = pantalla llena")
    procesar.add_argument("--sin-subtitulos", action="store_true")
    sub.add_parser("revisar", help="Comprueba la instalación y la conexión con OBS")
    args = parser.parse_args(argv)
    command = {"procesar": cmd_procesar, "revisar": cmd_revisar}.get(args.cmd, cmd_iniciar)
    return command(args)


if __name__ == "__main__":
    sys.exit(main())
