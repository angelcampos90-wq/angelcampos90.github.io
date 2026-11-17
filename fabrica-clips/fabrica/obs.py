"""Conexión con OBS por WebSocket: guardar replays y escuchar el micrófono."""
from __future__ import annotations

import logging
import threading
import time

from .autoclip import PeakDetector, to_db
from .config import Config

# La librería imprime un error largo cada vez que OBS está cerrado; lo callamos.
logging.getLogger("obsws_python").setLevel(logging.CRITICAL)

HINT_REPLAY = (
    "Activa el búfer de repetición en OBS: Ajustes → Salida → Búfer de "
    "repetición → Activar."
)


class ObsLink:
    def __init__(self, config: Config, on_replay_saved=None):
        self.config = config
        self.on_replay_saved = on_replay_saved or (lambda path: None)
        self._lock = threading.RLock()
        self._req = None
        self._events = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._detector: PeakDetector | None = None
        self._detector_key = None
        self.connected = False
        self.replay_active = False
        self.record_dir = ""
        self.inputs: list[str] = []
        self.error = ""
        self.level_db = -100.0
        self.last_auto = 0.0

    # ---- ciclo de vida ---------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="obs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._disconnect()

    def reconnect(self) -> None:
        """Tras cambiar host/puerto/contraseña en el panel."""
        self._disconnect()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self.connected:
                self._connect()
            else:
                self._refresh()
            self._stop.wait(3.0)

    def _connect(self) -> None:
        try:
            import obsws_python as obs
        except ImportError:
            self.error = "Falta obsws-python. Ejecuta instalar.command."
            return
        settings = self.config.get("obs")
        params = dict(host=settings["host"], port=int(settings["port"]),
                      password=settings.get("password") or "", timeout=3)
        try:
            req = obs.ReqClient(**params)
            events = obs.EventClient(
                **params, subs=obs.Subs.LOW_VOLUME | obs.Subs.INPUTVOLUMEMETERS
            )
        except Exception as exc:
            text = str(exc).lower()
            if "authentication" in text or "identify" in text:
                self.error = ("OBS pide contraseña: cópiala de Herramientas → Ajustes "
                              "del servidor WebSocket y pégala en Ajustes del panel.")
            else:
                self.error = ("No encuentro OBS. Ábrelo y activa Herramientas → "
                              "Ajustes del servidor WebSocket → Activar servidor.")
            return
        events.callback.register([self.on_replay_buffer_saved, self.on_input_volume_meters])
        with self._lock:
            self._req, self._events = req, events
            self.connected = True
            self.error = ""
        self._refresh()

    def _disconnect(self) -> None:
        with self._lock:
            req, events = self._req, self._events
            self._req = self._events = None
            self.connected = False
            self.replay_active = False
            self.level_db = -100.0
        for client in (req, events):
            try:
                if client is not None:
                    client.base_client.ws.close()
            except Exception:
                pass

    def _send(self, method: str, *args):
        """Una petición a OBS; cualquier fallo de red marca desconexión."""
        from obsws_python.error import OBSSDKRequestError

        with self._lock:
            if self._req is None:
                raise ConnectionError("OBS no está conectado.")
            try:
                return getattr(self._req, method)(*args)
            except OBSSDKRequestError:
                raise  # OBS respondió, pero rechazó la petición
            except Exception:
                self._disconnect()
                raise ConnectionError("Se perdió la conexión con OBS.")

    def _refresh(self) -> None:
        try:
            self.replay_active = bool(self._send("get_replay_buffer_status").output_active)
        except ConnectionError:
            return
        except Exception:
            self.replay_active = False  # búfer de repetición desactivado en OBS
        try:
            self.record_dir = self._send("get_record_directory").record_directory
        except Exception:
            pass
        try:
            listing = self._send("get_input_list").inputs
            self.inputs = [item.get("inputName", "") for item in listing]
        except Exception:
            pass

    # ---- acciones --------------------------------------------------------
    def save_replay(self) -> tuple[bool, str]:
        """Guarda el replay (lo mismo que el atajo 'Guardar repetición')."""
        if not self.connected:
            return False, self.error or "OBS no está conectado."
        try:
            if not self.replay_active:
                try:
                    self._send("start_replay_buffer")
                except ConnectionError:
                    raise
                except Exception:
                    return False, HINT_REPLAY
                time.sleep(1.0)
                self.replay_active = True
                return True, ("Búfer de repetición iniciado. Vuelve a pulsar CLIP "
                              "cuando pase algo bueno.")
            self._send("save_replay_buffer")
            return True, "Clip guardado. Aparecerá aquí en unos segundos."
        except ConnectionError as exc:
            return False, str(exc)
        except Exception as exc:
            return False, f"OBS no pudo guardar el replay: {exc}"

    # ---- eventos (los llama obsws-python por nombre) ---------------------
    def on_replay_buffer_saved(self, data) -> None:
        path = getattr(data, "saved_replay_path", "")
        if path:
            self.on_replay_saved(path)

    def on_input_volume_meters(self, data) -> None:
        auto = self.config.get("autoclip")
        target = auto.get("input") or ""
        if not target:
            return
        for item in getattr(data, "inputs", []) or []:
            if item.get("inputName") != target:
                continue
            channels = item.get("inputLevelsMul") or []
            peak = max((ch[1] for ch in channels if len(ch) > 1), default=0.0)
            self.level_db = round(to_db(peak), 1)
            if auto.get("enabled"):
                self._feed_detector(auto)
            return

    def _feed_detector(self, auto: dict) -> None:
        key = (auto["threshold_db"], auto["hold_ms"], auto["cooldown_s"])
        if self._detector is None or key != self._detector_key:
            self._detector = PeakDetector(auto["threshold_db"], auto["hold_ms"], auto["cooldown_s"])
            self._detector_key = key
        if self._detector.feed(time.monotonic(), self.level_db):
            self.last_auto = time.time()
            # Espera unos segundos para que el replay incluya la reacción completa.
            timer = threading.Timer(float(auto.get("delay_s", 5)), self.save_replay)
            timer.daemon = True
            timer.start()

    def status(self) -> dict:
        return {
            "connected": self.connected,
            "replay_active": self.replay_active,
            "record_dir": self.record_dir,
            "inputs": self.inputs,
            "error": self.error,
            "level_db": self.level_db,
            "last_auto": self.last_auto,
        }
