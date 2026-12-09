import json
import pytest
import app as dash


@pytest.fixture
def store():
    return dash.SensorStore(dash.TOPICS)


@pytest.fixture
def client(store):
    return dash.create_app(store).test_client()


# --- payload processing -------------------------------------------------
def test_parse_json_object():
    assert dash.parse_payload(b'{"temperature": 23.5}') == {"temperature": 23.5}


def test_parse_number_and_text():
    assert dash.parse_payload(b"42") == 42
    assert dash.parse_payload(b"pressed") == "pressed"


@pytest.mark.parametrize("bad", [b"", b"   ", b"\xff\xfe", b"{broken", b"[1,", b"NaN"])
def test_parse_malformed(bad):
    with pytest.raises(ValueError):
        dash.parse_payload(bad)


# --- storage and retrieval ---------------------------------------------
def test_store_update_and_get(store):
    store.update("arduino/knob", {"value": 10}, "raw")
    item = store.get("arduino/knob")
    assert item["value"] == {"value": 10}
    assert item["raw"] == "raw"


def test_snapshot_has_all_topics_even_without_data(store):
    snap = store.snapshot()
    assert set(snap) == set(dash.TOPICS)
    assert all(v is None for v in snap.values())


# --- message handling ---------------------------------------------------
def test_handle_valid_message(store):
    assert dash.handle_message(store, "arduino/thermo", b'{"temperature": 21}') is True
    assert store.get("arduino/thermo")["value"]["temperature"] == 21


def test_handle_invalid_message_is_counted_not_stored(store):
    assert dash.handle_message(store, "arduino/thermo", b"{oops") is False
    assert store.get("arduino/thermo") is None
    assert store.status()["errors"] == 1


def test_handle_unsupported_topic(store):
    assert dash.handle_message(store, "other/topic", b"1") is False
    assert store.get("other/topic") is None
    assert store.status()["errors"] == 0


# --- Flask --------------------------------------------------------------
def test_flask_available(client):
    assert client.get("/").status_code == 200
    assert client.get("/health").get_json() == {"ok": True}


def test_api_sensors_without_data(client):
    r = client.get("/api/sensors")
    assert r.status_code == 200
    body = r.get_json()
    assert set(body["sensors"]) == set(dash.TOPICS)
    assert all(v is None for v in body["sensors"].values())
    assert body["status"]["connected"] is False


def test_api_sensors_with_data_and_status(store, client):
    dash.handle_message(store, "arduino/distance", json.dumps({"distance": 77}).encode())
    store.set_status(True, "connected")
    body = client.get("/api/sensors").get_json()
    assert body["sensors"]["arduino/distance"]["value"] == {"distance": 77}
    assert client.get("/api/status").get_json()["connected"] is True
