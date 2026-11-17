"""Panel web: API, video por rangos, acceso desde el celular y ajustes."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest
from conftest import FakeTranscriber, needs_ffmpeg, wait_for

from fabrica import server as server_module
from fabrica.server import App, make_server


class Client:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"

    def request(self, path, method="GET", body=None, headers=None):
        data = None
        headers = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(req, timeout=20) as res:
                return res.status, dict(res.headers), res.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), err.read()

    def json(self, path, **kwargs):
        status, _, body = self.request(path, **kwargs)
        return status, json.loads(body)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@pytest.fixture
def running(config):
    app = App(config, transcriber=FakeTranscriber())
    app.watcher.interval = 0.2
    app.start(with_obs=False)
    server = make_server(app, host="127.0.0.1", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield app, Client(server.server_address[1])
    server.shutdown()
    server.server_close()
    app.watcher.stop()


def ready_clip(app, sample):
    clip = app.worker.enqueue_source(str(sample))
    wait_for(lambda: app.store.get(clip["id"])["status"] in ("ready", "error"), timeout=90)
    assert app.store.get(clip["id"])["status"] == "ready"
    return clip["id"]


def test_page_and_state_hide_secrets(running):
    app, client = running
    app.config.update({"obs": {"password": "secreta"}})
    status, headers, body = client.request("/")
    assert status == 200 and b"F\xc3\xa1brica de Clips" in body
    status, state = client.json("/api/state")
    assert status == 200 and state["local"] is True
    assert state["config"]["obs"]["password"] == "••••"
    assert "token" not in state["config"]["panel"]
    assert "secreta" not in json.dumps(state)
    assert state["obs"]["connected"] is False
    assert client.request("/nada")[0] == 404


def test_posts_require_json_and_same_origin(running):
    app, client = running
    assert client.request("/api/clip", method="POST",
                          headers={"Content-Type": "text/plain"})[0] == 400
    assert client.request("/api/clip", method="POST", body={},
                          headers={"Origin": "http://otra-pagina.example"})[0] == 403
    status, result = client.json("/api/clip", method="POST", body={})
    assert status == 200 and result["ok"] is False  # OBS cerrado: lo explica


def test_phone_needs_token(running, monkeypatch):
    app, client = running
    monkeypatch.setattr(server_module.Handler, "is_local", lambda self: False)
    token = app.config.get("panel", "token")
    assert client.request("/")[0] == 403
    assert client.request("/api/state")[0] == 403
    assert client.request("/?k=incorrecto")[0] == 403
    assert client.request("/api/clip", method="POST", body={})[0] == 403
    status, headers, _ = client.request(f"/?k={token}")
    assert status == 303 and headers["Location"] == "/"
    cookie = headers["Set-Cookie"].split(";")[0]
    assert "HttpOnly" in headers["Set-Cookie"]
    status, state = client.json("/api/state", headers={"Cookie": cookie})
    assert status == 200 and state["local"] is False and state["phone_url"] == ""
    assert client.request("/api/qr.svg", headers={"Cookie": cookie})[0] == 403


def test_settings_update_and_mask_roundtrip(running):
    app, client = running
    app.config.update({"obs": {"password": "secreta"}})
    status, result = client.json("/api/settings", method="POST", body={
        "zoom": 2.2, "captions": False, "hashtags": "#gta6",
        "obs": {"password": "••••", "port": 4460},
        "autoclip": {"enabled": True, "input": "Mic/Aux", "threshold_db": -12},
        "panel": {"token": "robado"}, "output_dir": "/tmp/otro",
    })
    assert status == 200 and result["ok"]
    assert app.config.get("zoom") == 2.2 and app.config.get("captions") is False
    assert app.config.get("obs", "password") == "secreta"  # la máscara no la pisa
    assert app.config.get("obs", "port") == 4460
    assert app.config.get("autoclip", "threshold_db") == -12.0
    assert app.config.get("panel", "token") != "robado"
    assert app.config.get("output_dir") != "/tmp/otro"
    stored = json.loads(app.config.path.read_text())
    assert stored["autoclip"]["input"] == "Mic/Aux"


@needs_ffmpeg
def test_watcher_picks_up_new_replay_only(running, sample_replay):
    import shutil

    app, client = running
    folder = app.watch_dir()
    shutil.copy(sample_replay, f"{folder}/grabacion-completa.mkv")  # no es un replay
    shutil.copy(sample_replay, f"{folder}/Replay 2026-11-19 00-12-33.mkv")
    clip = wait_for(lambda: next(iter(app.store.all()), None), timeout=15)
    assert clip["source"].endswith("Replay 2026-11-19 00-12-33.mkv")
    wait_for(lambda: app.store.get(clip["id"])["status"] == "ready", timeout=90)
    assert len(app.store.all()) == 1


@needs_ffmpeg
def test_review_flow_over_http(running, sample_replay):
    app, client = running
    clip_id = ready_clip(app, sample_replay)

    status, state = client.json("/api/state")
    listed = state["clips"][0]
    assert listed["id"] == clip_id and listed["file"] == "muestra.mkv"
    assert "source" not in listed  # no se exponen rutas completas

    # Video por rangos (lo que necesita Safari en el iPhone)
    size = app.worker.video_path(clip_id).stat().st_size
    status, headers, body = client.request(f"/media/{clip_id}.mp4", headers={"Range": "bytes=0-99"})
    assert status == 206 and len(body) == 100
    assert headers["Content-Range"] == f"bytes 0-99/{size}"
    status, headers, body = client.request(f"/media/{clip_id}.mp4", headers={"Range": "bytes=-10"})
    assert status == 206 and len(body) == 10
    assert client.request(f"/media/{clip_id}.mp4", headers={"Range": f"bytes={size}-"})[0] == 416
    status, headers, body = client.request(f"/media/{clip_id}.mp4")
    assert status == 200 and len(body) == size and headers["Accept-Ranges"] == "bytes"
    assert client.request(f"/media/{clip_id}.jpg")[0] == 200
    assert client.request("/media/..%2F..%2Fconfig.mp4")[0] == 404
    assert client.request("/media/no-existe.mp4")[0] == 404

    # Título, descarga con nombre, aprobar, descartar, vaciar
    version = app.store.get(clip_id)["version"]
    status, result = client.json(f"/api/clips/{clip_id}", method="POST",
                                 body={"action": "update", "title": "Choque increíble"})
    assert result["ok"] and result["version"] == version + 1
    _, headers, _ = client.request(f"/media/{clip_id}.mp4?dl=1", method="HEAD")
    assert 'filename="choque-increible.mp4"' in headers["Content-Disposition"]

    _, result = client.json(f"/api/clips/{clip_id}", method="POST", body={"action": "approve"})
    assert result["ok"] and app.store.get(clip_id)["status"] == "approved"
    assert client.json(f"/api/clips/{clip_id}", method="POST", body={"action": "volar"})[0] == 409
    assert client.json("/api/clips/no-existe", method="POST", body={"action": "approve"})[0] == 409

    client.json(f"/api/clips/{clip_id}", method="POST", body={"action": "discard"})
    video = app.worker.video_path(clip_id)
    assert video.exists()
    _, result = client.json("/api/purge", method="POST", body={})
    assert result == {"ok": True, "removed": 1}
    assert not video.exists() and app.store.all() == []
    assert sample_replay.exists()  # el original de OBS no se toca
