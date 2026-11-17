"""Panel web local: botón CLIP, revisión de clips y ajustes."""
from __future__ import annotations

import hmac
import io
import json
import os
import shutil
import socket
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, render
from .config import Config
from .obs import ObsLink
from .store import ClipStore
from .watcher import Watcher
from .worker import Worker, slugify

WEB_DIR = Path(__file__).resolve().parent / "web"
COOKIE = "fabrica"
LOCAL_ADDRESSES = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
CLIP_FIELDS = (
    "id", "status", "stage", "error", "warning", "title", "text", "duration",
    "source_duration", "start", "end", "zoom", "has_captions", "created", "version",
)


def lan_ip() -> str:
    """IP de esta Mac en la red wifi (para abrir el panel desde el celular)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))  # no envía nada; solo elige interfaz
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


class App:
    """Une configuración, cola de trabajo, vigilante de carpeta y OBS."""

    def __init__(self, config: Config | None = None, transcriber=None):
        self.config = config or Config()
        self.store = ClipStore(self.config.output_dir())
        self.worker = Worker(self.config, self.store, transcriber=transcriber)
        self.watcher = Watcher(
            self.watch_dir, lambda: self.config.get("replay_prefix"),
            self.worker.enqueue_source,
        )
        self.obs = ObsLink(self.config, on_replay_saved=self.watcher.add)

    def watch_dir(self) -> str:
        configured = self.config.get("watch_dir")
        if configured:
            return os.path.expanduser(configured)
        return self.obs.record_dir or os.path.expanduser("~/Movies")

    def start(self, with_obs: bool = True) -> None:
        self.worker.start()
        self.watcher.start()
        if with_obs:
            self.obs.start()

    def phone_url(self) -> str:
        address = lan_ip()
        if not address:
            return ""
        port = self.config.get("panel", "port")
        return f"http://{address}:{port}/?k={self.config.get('panel', 'token')}"

    def state(self, local: bool) -> dict:
        clips = [{k: c.get(k) for k in CLIP_FIELDS} | {"file": os.path.basename(c["source"])}
                 for c in self.store.all()]
        free_gb = shutil.disk_usage(self.config.output_dir()).free / 1e9
        return {
            "version": __version__,
            "local": local,
            "phone_url": self.phone_url() if local else "",
            "obs": self.obs.status(),
            "watch_dir": self.watch_dir(),
            "output_dir": str(self.config.output_dir()),
            "free_gb": round(free_gb, 1),
            "max_zoom": round(render.max_zoom(16, 9), 2),
            "config": self.config.public(),
            "clips": clips,
        }

    def apply_settings(self, changes: dict) -> None:
        before = self.config.get()
        if isinstance(changes.get("obs"), dict) and changes["obs"].get("password") == "••••":
            changes["obs"].pop("password")  # el panel devolvió la máscara: no cambió
        self.config.update(changes)
        after = self.config.get()
        if (before["whisper_model"], before["language"]) != (after["whisper_model"], after["language"]):
            self.worker._transcriber = None
        if before["obs"] != after["obs"]:
            self.obs.reconnect()

    def clip_action(self, clip_id: str, body: dict) -> dict | None:
        action = body.get("action")
        if action == "update":
            return self.store.update(clip_id, title=str(body.get("title", ""))[:150])
        if action == "approve":
            if "title" in body:
                self.store.update(clip_id, title=str(body["title"])[:150])
            return self.worker.approve(clip_id)
        if action == "discard":
            return self.worker.discard(clip_id)
        if action == "restore":
            return self.worker.restore(clip_id)
        if action == "rerender":
            return self.worker.rerender(
                clip_id, zoom=body.get("zoom"), start=body.get("start"), end=body.get("end")
            )
        return None

    def purge_discarded(self) -> int:
        """Borra los archivos generados de los clips descartados (no el replay original)."""
        count = 0
        for clip in self.store.all():
            if clip["status"] != "discarded":
                continue
            self.worker.video_path(clip["id"]).unlink(missing_ok=True)
            self.worker.thumb_path(clip["id"]).unlink(missing_ok=True)
            shutil.rmtree(self.config.output_dir() / "work" / clip["id"], ignore_errors=True)
            self.store.remove(clip["id"])
            count += 1
        return count


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FabricaClips/" + __version__
    app: App  # se asigna en make_server

    def log_message(self, fmt, *args):  # silencio: no llenar la Terminal
        return

    # ---- seguridad -------------------------------------------------------
    def is_local(self) -> bool:
        return self.client_address[0] in LOCAL_ADDRESSES

    def token_ok(self, value: str | None) -> bool:
        token = self.app.config.get("panel", "token") or ""
        return bool(value) and hmac.compare_digest(str(value), token)

    def authed(self, query: dict) -> bool:
        if self.is_local():
            return True
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if COOKIE in cookie and self.token_ok(cookie[COOKIE].value):
            return True
        return self.token_ok((query.get("k") or [None])[0])

    def same_origin(self) -> bool:
        """Bloquea que otra página web mande órdenes al panel."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return urlparse(origin).netloc == self.headers.get("Host", "")

    # ---- respuestas ------------------------------------------------------
    def send_bytes(self, data: bytes, ctype: str, status: int = 200, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, payload, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", status)

    def send_text(self, text: str, status: int):
        self.send_bytes(text.encode("utf-8"), "text/plain; charset=utf-8", status)

    def send_file(self, path: Path, ctype: str, download_name: str | None = None):
        try:
            size = path.stat().st_size
        except OSError:
            return self.send_text("No existe.", 404)
        start, end, status = 0, size - 1, 200
        header = self.headers.get("Range", "")
        if header.startswith("bytes="):
            first, _, last = header[6:].split(",")[0].strip().partition("-")
            try:
                if first == "":
                    start = max(0, size - int(last))
                else:
                    start = int(first)
                    end = min(int(last), size - 1) if last else size - 1
            except ValueError:
                start = size  # fuerza el 416 de abajo
            if start >= size or start > end:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "private, max-age=3600")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(path, "rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # el navegador cerró el video: normal

    # ---- rutas -----------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if not self.authed(query):
            return self.send_text(
                "Acceso bloqueado. Abre el panel en la Mac y escanea el código QR "
                "con el celular.", 403,
            )
        path = url.path
        if path == "/":
            if not self.is_local() and self.token_ok((query.get("k") or [None])[0]):
                # Guarda el acceso en una cookie y limpia el enlace.
                token = self.app.config.get("panel", "token")
                return self.send_bytes(b"", "text/plain", 303, {
                    "Location": "/",
                    "Set-Cookie": f"{COOKIE}={token}; Path=/; Max-Age=31536000; "
                                  "HttpOnly; SameSite=Lax",
                })
            page = (WEB_DIR / "index.html").read_bytes()
            return self.send_bytes(page, "text/html; charset=utf-8")
        if path == "/api/state":
            return self.send_json(self.app.state(self.is_local()))
        if path == "/api/qr.svg":
            if not self.is_local():
                return self.send_text("Solo desde la Mac.", 403)
            return self.send_qr()
        if path.startswith("/media/"):
            name = path[len("/media/"):]
            clip_id, _, ext = name.rpartition(".")
            clip = self.app.store.get(clip_id)
            if not clip or ext not in ("mp4", "jpg"):
                return self.send_text("No existe.", 404)
            if ext == "jpg":
                return self.send_file(self.app.worker.thumb_path(clip_id), "image/jpeg")
            download = None
            if "dl" in query:
                download = slugify(clip.get("title") or "", clip_id) + ".mp4"
            return self.send_file(self.app.worker.video_path(clip_id), "video/mp4", download)
        return self.send_text("No existe.", 404)

    def send_qr(self):
        url = self.app.phone_url()
        if not url:
            return self.send_text("Sin red wifi.", 404)
        try:
            import segno
        except ImportError:
            return self.send_text("Falta segno.", 404)
        buffer = io.BytesIO()
        segno.make(url, error="m").save(buffer, kind="svg", scale=6, border=2,
                                        dark="#000", light="#fff")
        self.send_bytes(buffer.getvalue(), "image/svg+xml")

    def read_json(self) -> dict | None:
        if "application/json" not in self.headers.get("Content-Type", ""):
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length > 65536:
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def do_POST(self):
        url = urlparse(self.path)
        body = self.read_json()
        if not self.authed(parse_qs(url.query)) or not self.same_origin():
            return self.send_text("Acceso bloqueado.", 403)
        if body is None:
            return self.send_text("Petición no válida.", 400)
        path = url.path
        if path == "/api/clip":
            ok, message = self.app.obs.save_replay()
            return self.send_json({"ok": ok, "message": message})
        if path == "/api/settings":
            self.app.apply_settings(body)
            return self.send_json({"ok": True})
        if path == "/api/purge":
            return self.send_json({"ok": True, "removed": self.app.purge_discarded()})
        if path.startswith("/api/clips/"):
            clip = self.app.clip_action(path[len("/api/clips/"):], body)
            if clip is None:
                return self.send_json({"ok": False, "message": "No se pudo aplicar."}, 409)
            return self.send_json({"ok": True, "version": clip.get("version")})
        return self.send_text("No existe.", 404)


def make_server(app: App, host: str = "0.0.0.0", port: int | None = None) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer((host, port or int(app.config.get("panel", "port"))), handler)
    server.daemon_threads = True
    return server
