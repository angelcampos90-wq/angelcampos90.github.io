"""Conexión con OBS contra un servidor simulado del protocolo obs-websocket v5."""
from __future__ import annotations

import time

import pytest
from conftest import FakeTranscriber, needs_ffmpeg, wait_for

pytest.importorskip("websockets")
pytest.importorskip("obsws_python")

from mock_obs import MockObs  # noqa: E402

from fabrica.obs import ObsLink  # noqa: E402
from fabrica.server import App  # noqa: E402


@pytest.fixture
def obs_dir(tmp_path):
    folder = tmp_path / "grabaciones"
    folder.mkdir()
    return folder


def point_at(config, mock, password=""):
    config.update({"obs": {"port": mock.port, "password": password}})


def test_connects_with_password_and_reads_obs_settings(config, obs_dir):
    mock = MockObs(obs_dir, password="secreta")
    try:
        point_at(config, mock, "secreta")
        link = ObsLink(config)
        link._connect()
        assert link.connected and link.error == ""
        assert link.record_dir == str(obs_dir)
        assert link.inputs == ["Mic/Aux", "Capturadora"]
        assert link.replay_active is False
        link.stop()
    finally:
        mock.close()


def test_wrong_password_explains_what_to_do(config, obs_dir):
    mock = MockObs(obs_dir, password="secreta")
    try:
        point_at(config, mock, "otra")
        link = ObsLink(config)
        link._connect()
        assert not link.connected
        assert "contraseña" in link.error
    finally:
        mock.close()


def test_obs_closed_explains_what_to_do(config):
    link = ObsLink(config)  # puerto 1: nadie escucha
    link._connect()
    assert not link.connected and "WebSocket" in link.error
    assert link.save_replay()[0] is False


def test_clip_button_starts_buffer_then_saves(config, obs_dir):
    mock = MockObs(obs_dir)
    try:
        point_at(config, mock)
        saved = []
        link = ObsLink(config, on_replay_saved=saved.append)
        link._connect()
        ok, message = link.save_replay()
        assert ok and "iniciado" in message and mock.replay_active
        assert "SaveReplayBuffer" not in mock.requests
        ok, _ = link.save_replay()
        assert ok
        wait_for(lambda: saved, timeout=5)
        assert saved[0].startswith(str(obs_dir)) and "Replay" in saved[0]
        link.stop()
    finally:
        mock.close()


def test_replay_buffer_disabled_in_obs_gives_hint(config, obs_dir):
    mock = MockObs(obs_dir)
    mock.replay_enabled = False
    try:
        point_at(config, mock)
        link = ObsLink(config)
        link._connect()
        ok, message = link.save_replay()
        assert not ok and "Búfer de repetición" in message
        assert link.connected  # un rechazo de OBS no es una desconexión
        link.stop()
    finally:
        mock.close()


def test_detects_obs_closing(config, obs_dir):
    mock = MockObs(obs_dir)
    point_at(config, mock)
    link = ObsLink(config)
    link._connect()
    assert link.connected
    mock.close()
    link._refresh()
    assert not link.connected


def feed_levels(mock, level, seconds):
    end = time.time() + seconds
    while time.time() < end:
        mock.emit_level(level)
        time.sleep(0.05)


def test_autoclip_saves_replay_after_a_shout(config, obs_dir):
    mock = MockObs(obs_dir)
    mock.replay_active = True
    try:
        point_at(config, mock)
        config.update({"autoclip": {"enabled": True, "input": "Mic/Aux", "threshold_db": -8,
                                    "hold_ms": 300, "delay_s": 0.2, "cooldown_s": 40}})
        link = ObsLink(config)
        link._connect()
        feed_levels(mock, 0.05, 0.6)  # hablar normal (-26 dB): nada
        assert "SaveReplayBuffer" not in mock.requests
        assert -27 < link.level_db < -25
        feed_levels(mock, 0.9, 0.7)  # grito (-1 dB)
        wait_for(lambda: "SaveReplayBuffer" in mock.requests, timeout=3)
        feed_levels(mock, 0.9, 0.7)  # sigue gritando: enfriamiento
        time.sleep(0.5)
        assert mock.requests.count("SaveReplayBuffer") == 1
        assert link.last_auto > 0
        link.stop()
    finally:
        mock.close()


def test_autoclip_off_only_measures_level(config, obs_dir):
    mock = MockObs(obs_dir)
    mock.replay_active = True
    try:
        point_at(config, mock)
        config.update({"autoclip": {"enabled": False, "input": "Mic/Aux", "delay_s": 0.1}})
        link = ObsLink(config)
        link._connect()
        feed_levels(mock, 0.9, 0.7)
        time.sleep(0.4)
        assert "SaveReplayBuffer" not in mock.requests
        assert link.level_db > -2
        link.stop()
    finally:
        mock.close()


@needs_ffmpeg
def test_full_flow_from_clip_button_to_ready_clip(config, obs_dir, sample_replay):
    """Botón CLIP → OBS guarda el replay → la app lo convierte sola."""
    mock = MockObs(obs_dir, sample=sample_replay)
    mock.replay_active = True
    try:
        point_at(config, mock)
        config.update({"watch_dir": ""})  # usar la carpeta que diga OBS
        app = App(config, transcriber=FakeTranscriber())
        app.watcher.interval = 0.2
        app.start()
        wait_for(lambda: app.obs.connected, timeout=10)
        assert app.watch_dir() == str(obs_dir)
        ok, _ = app.obs.save_replay()
        assert ok
        clip = wait_for(
            lambda: next((c for c in app.store.all() if c["status"] in ("ready", "error")), None),
            timeout=90,
        )
        assert clip["status"] == "ready", clip["error"]
        assert clip["has_captions"]
        assert len(app.store.all()) == 1  # evento + carpeta no lo duplican
        app.obs.stop()
        app.watcher.stop()
    finally:
        mock.close()
