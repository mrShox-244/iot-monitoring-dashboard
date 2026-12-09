# IoT Monitoring Dashboard

Flask + MQTT dashboard for Arduino UNO R4 WiFi (topics arduino/thermo, distance, knob, movement, buttons).

## Quick start

    pip install -r requirements.txt
    pytest -q                          # tests need no broker or Arduino
    SIMULATE=1 python app.py           # PowerShell: $env:SIMULATE=1; python app.py
    python app.py                      # real data (needs the broker's Wi-Fi)

Open http://localhost:5000. Broker: MQTT_HOST / MQTT_PORT (default 192.168.232.253:1883).

## Files

| File | Purpose |
|---|---|
| app.py, templates/index.html | Application |
| tests/test_app.py | Unit tests |
| requirements.txt, Dockerfile | Dependencies and container |
| Jenkinsfile | CI/CD pipeline (polls GitHub every ~2 min) |
| agent.py | RAG coding agent: `--index`, `--search <query>`, or run it for a task |
| probe.py | Task 1: print real MQTT payloads (run on the broker's Wi-Fi) |
| jenkins/ | Scripts to start Jenkins in Docker (optional, not needed in the repo) |
| scripts/ | Git helpers (BOM/LF fix) |

## Agent

    pip install requests beautifulsoup4
    python agent.py --index
    python agent.py --search how to reconnect paho mqtt client
    python agent.py                    # development task -> tests -> approval -> push

Without an API key it runs in manual mode (copy llm_prompt.md into any AI chat, save the
answer as llm_reply.md). With a key: ANTHROPIC_API_KEY, or LLM_API_KEY + LLM_MODEL (+ LLM_BASE_URL).

## First push to GitHub

    git init
    git add .
    git commit -m "init"
    git branch -M main
    git remote add origin <REPO_URL>
    git push -u origin main
