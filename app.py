"""Real-time IoT dashboard: MQTT (Arduino UNO R4 WiFi) -> Flask -> browser."""
import json
import logging
import math
import os
import random
import threading
import time

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, render_template

MQTT_HOST = os.getenv("MQTT_HOST", "192.168.232.253")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

log = logging.getLogger("dashboard")


class SensorStore:
    """Thread-safe storage: MQTT thread writes, Flask threads read."""

    def __init__(self, topics):
        self._lock = threading.Lock()
        self._topics = list(topics)
        self._data = {}
        self._errors = 0
        self._connected = False
        self._detail = "not started"

    @property
    def topics(self):
        return list(self._topics)

    def update(self, topic, value, raw):
        with self._lock:
            self._data[topic] = {"value": value, "raw": raw, "ts": time.time()}

    def get(self, topic):
        with self._lock:
            item = self._data.get(topic)
            return dict(item) if item else None

    def snapshot(self):
        """Every supported topic is present; topics without data are None."""
        with self._lock:
            return {t: (dict(self._data[t]) if t in self._data else None)
                    for t in self._topics}

    def count_error(self):
        with self._lock:
            self._errors += 1

    def set_status(self, connected, detail=""):
        with self._lock:
            self._connected = bool(connected)
            self._detail = detail

    def status(self):
        with self._lock:
            return {"connected": self._connected, "detail": self._detail,
                    "errors": self._errors, "broker": f"{MQTT_HOST}:{MQTT_PORT}"}


def parse_payload(payload):
    """bytes -> python value. Raises ValueError for malformed payloads.

    Accepts JSON (object/array/number/bool) or a short plain-text/number string.
    Text that looks like JSON ('{' or '[') but does not parse is malformed.
    """
    if not isinstance(payload, (bytes, bytearray)):
        raise ValueError("payload must be bytes")
    try:
        text = payload.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ValueError("payload is not valid UTF-8") from exc
    if not text:
        raise ValueError("empty payload")
    if len(text) > 4096:
        raise ValueError("payload too large")
    try:
        value = json.loads(text)
    except ValueError:
        if text[0] in "{[":
            raise ValueError("broken JSON")
        return text  # plain text such as "pressed"
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def handle_message(store, topic, payload):
    """Process one MQTT message. Returns True if it was stored."""
    if topic not in store.topics:
        log.warning("Unsupported topic ignored: %s", topic)
        return False
    try:
        value = parse_payload(payload)
    except ValueError as exc:
        log.warning("Malformed message on %s: %s", topic, exc)
        store.count_error()
        return False
    raw = bytes(payload).decode("utf-8", errors="replace")
    store.update(topic, value, raw)
    return True


def create_mqtt_client(store, host=MQTT_HOST, port=MQTT_PORT):
    """Build client with auto-reconnect. Does not connect by itself."""
    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)  # paho 2.x
        v2 = True
    except AttributeError:
        client = mqtt.Client()  # paho 1.x
        v2 = False

    def on_connect(c, userdata, flags, rc, *args):
        code = getattr(rc, "value", rc)
        if code == 0:
            for t in store.topics:  # re-subscribe after every reconnect
                c.subscribe(t)
            store.set_status(True, "connected")
        else:
            store.set_status(False, f"connect refused (rc={code})")

    def on_disconnect(c, userdata, *args):
        store.set_status(False, "disconnected, retrying")

    def on_message(c, userdata, msg):
        try:
            handle_message(store, msg.topic, msg.payload)
        except Exception:  # never let a callback kill the network thread
            log.exception("Unexpected error handling %s", msg.topic)
            store.count_error()

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client._dash_host, client._dash_port = host, port
    return client


def start_mqtt(client):
    """connect_async + loop_start: works even if the broker is down at startup."""
    client.connect_async(client._dash_host, client._dash_port, keepalive=30)
    client.loop_start()


def start_simulator(store):
    """Fake data for demos without Arduino (SIMULATE=1)."""
    def run():
        n = 0
        store.set_status(True, "simulator")
        while True:
            n += 1
            store.update("arduino/thermo", {"temperature": round(22 + 2 * math.sin(n / 10), 1)}, "sim")
            store.update("arduino/distance", {"distance": random.randint(5, 200)}, "sim")
            store.update("arduino/knob", {"value": int(512 + 500 * math.sin(n / 8))}, "sim")
            store.update("arduino/movement", {"moving": random.random() > 0.7}, "sim")
            store.update("arduino/buttons", {"a": random.random() > 0.8, "b": random.random() > 0.8}, "sim")
            time.sleep(1)
    threading.Thread(target=run, daemon=True).start()


def create_app(store=None):
    app = Flask(__name__)
    app.config["STORE"] = store or SensorStore(TOPICS)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return jsonify(ok=True)

    @app.get("/api/status")
    def api_status():
        return jsonify(app.config["STORE"].status())

    @app.get("/api/sensors")
    def api_sensors():
        s = app.config["STORE"]
        return jsonify(sensors=s.snapshot(), status=s.status(), server_time=time.time())

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    store = SensorStore(TOPICS)
    if os.getenv("SIMULATE") == "1":
        start_simulator(store)
    else:
        start_mqtt(create_mqtt_client(store))
    create_app(store).run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")),
                          threaded=True, use_reloader=False)
