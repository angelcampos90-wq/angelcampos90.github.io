"""OBS simulado: habla el protocolo obs-websocket v5 lo justo para las pruebas."""
from __future__ import annotations

import base64
import hashlib
import json
import shutil
import threading
import time
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

OUTPUTS = 1 << 6
VOLUME_METERS = 1 << 16


class MockObs:
    def __init__(self, record_dir: Path, sample: Path | None = None, password: str = ""):
        self.record_dir = Path(record_dir)
        self.sample = sample
        self.password = password
        self.replay_active = False
        self.replay_enabled = True
        self.requests: list[str] = []
        self._clients: list[tuple[object, int]] = []
        self._lock = threading.Lock()
        self._counter = 0
        self._server = serve(self._handle, "127.0.0.1", 0)
        self.port = self._server.socket.getsockname()[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        with self._lock:
            clients = [c for c, _ in self._clients]
        for client in clients:
            try:
                client.close()
            except Exception:
                pass
        self._server.shutdown()

    # ---- protocolo -------------------------------------------------------
    def _handle(self, ws) -> None:
        hello = {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}
        salt, challenge = "sal-de-prueba", "reto-de-prueba"
        if self.password:
            hello["authentication"] = {"salt": salt, "challenge": challenge}
        ws.send(json.dumps({"op": 0, "d": hello}))
        try:
            identify = json.loads(ws.recv())["d"]
            if self.password:
                secret = base64.b64encode(hashlib.sha256((self.password + salt).encode()).digest())
                expected = base64.b64encode(
                    hashlib.sha256(secret + challenge.encode()).digest()
                ).decode()
                if identify.get("authentication") != expected:
                    ws.close(4009, "Authentication failed.")
                    return
            ws.send(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
            with self._lock:
                self._clients.append((ws, int(identify.get("eventSubscriptions", 0))))
            while True:
                message = json.loads(ws.recv())
                if message.get("op") == 6:
                    ws.send(json.dumps({"op": 7, "d": self._respond(message["d"])}))
        except ConnectionClosed:
            pass
        finally:
            with self._lock:
                self._clients = [(c, s) for c, s in self._clients if c is not ws]

    def _respond(self, request: dict) -> dict:
        kind = request["requestType"]
        self.requests.append(kind)
        ok, code, comment, data = True, 100, None, None
        if kind == "GetReplayBufferStatus":
            if self.replay_enabled:
                data = {"outputActive": self.replay_active}
            else:
                ok, code, comment = False, 604, "Replay buffer is not available."
        elif kind == "StartReplayBuffer":
            if self.replay_enabled:
                self.replay_active = True
            else:
                ok, code, comment = False, 604, "Replay buffer is not available."
        elif kind == "SaveReplayBuffer":
            if self.replay_active:
                threading.Thread(target=self._write_replay, daemon=True).start()
            else:
                ok, code, comment = False, 501, "Output is not running."
        elif kind == "GetRecordDirectory":
            data = {"recordDirectory": str(self.record_dir)}
        elif kind == "GetInputList":
            data = {"inputs": [
                {"inputName": "Mic/Aux", "inputKind": "coreaudio_input_capture"},
                {"inputName": "Capturadora", "inputKind": "macos-avcapture"},
            ]}
        else:
            ok, code, comment = False, 204, "Unknown request type."
        status = {"result": ok, "code": code}
        if comment:
            status["comment"] = comment
        response = {"requestType": kind, "requestId": request["requestId"], "requestStatus": status}
        if data is not None:
            response["responseData"] = data
        return response

    def _write_replay(self) -> None:
        self._counter += 1
        name = time.strftime("Replay %Y-%m-%d %H-%M-%S") + f"-{self._counter}.mkv"
        target = self.record_dir / name
        if self.sample:
            shutil.copy(self.sample, target)
        self.emit("ReplayBufferSaved", OUTPUTS, {"savedReplayPath": str(target)})

    # ---- eventos ---------------------------------------------------------
    def emit(self, event: str, intent: int, data: dict) -> None:
        payload = json.dumps({"op": 5, "d": {
            "eventType": event, "eventIntent": intent, "eventData": data,
        }})
        with self._lock:
            clients = list(self._clients)
        for client, subscriptions in clients:
            if subscriptions & intent:
                try:
                    client.send(payload)
                except ConnectionClosed:
                    pass

    def emit_level(self, level: float, name: str = "Mic/Aux") -> None:
        self.emit("InputVolumeMeters", VOLUME_METERS, {"inputs": [
            {"inputName": name, "inputUuid": "uuid-mic",
             "inputLevelsMul": [[level * 0.7, level, level], [level * 0.7, level, level]]},
            {"inputName": "Capturadora", "inputUuid": "uuid-cap",
             "inputLevelsMul": [[0.9, 1.0, 1.0]]},
        ]})
