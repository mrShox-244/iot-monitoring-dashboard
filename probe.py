import json, time
import paho.mqtt.client as mqtt

BROKER, PORT = "192.168.232.253", 1883
TOPICS = ["arduino/thermo", "arduino/distance", "arduino/knob",
          "arduino/movement", "arduino/buttons"]
DURATION = 40  # секунд
seen = {}

def on_connect(client, userdata, flags, rc, *args):
    print("Connected, rc =", rc)
    for t in TOPICS:
        client.subscribe(t)

def on_message(client, userdata, msg):
    raw = msg.payload.decode("utf-8", errors="replace")
    count = seen.get(msg.topic, 0) + 1
    seen[msg.topic] = count
    if count <= 5:  # первые 5 сообщений каждого топика
        try:
            parsed = json.loads(raw)
            info = f"JSON {type(parsed).__name__}: {parsed}"
        except ValueError:
            info = "NOT JSON"
        print(f"[{msg.topic}] raw={raw!r} -> {info}")

try:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)  # paho-mqtt 2.x
except AttributeError:
    client = mqtt.Client()  # paho-mqtt 1.x
client.on_connect = on_connect
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.loop_start()
print(f"Слушаю {DURATION} сек. Покрутите ручку, нажмите кнопки, помашите рукой перед датчиком.")
time.sleep(DURATION)
client.loop_stop()
print("\nИтого сообщений:", seen)