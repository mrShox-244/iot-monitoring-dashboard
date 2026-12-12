"""RAG coding agent for the IoT dashboard.

No local models are required:
  * retrieval  = BM25 keyword search over downloaded documentation (pure Python)
  * generation = cloud LLM API, or "manual" mode (copy prompt -> paste reply)
"""
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import requests
from bs4 import BeautifulSoup


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATABASE = Path("knowledge.json")
CONTEXT = Path("rag_context.md")              # retrieved documentation
PROJECT_CONTEXT = Path("project_context.md")  # broker, topics, rules (generated)
PROMPT_FILE = Path("llm_prompt.md")           # manual mode: prompt to copy
REPLY_FILE = Path("llm_reply.md")             # manual mode: reply to paste

CHUNK_SIZE = 1200
TOP_K = 5
MAX_ATTEMPTS = 3

# --- LLM backend ------------------------------------------------------------
# LLM_PROVIDER: "anthropic" | "openai" | "manual"  (auto-detected from keys)
#   anthropic: ANTHROPIC_API_KEY, optional LLM_MODEL
#   openai   : LLM_API_KEY, LLM_MODEL, optional LLM_BASE_URL
#              (any OpenAI-compatible service)
#   ollama   : local model, no key (LLM_MODEL default qwen2.5-coder:3b,
#              OLLAMA_URL default http://127.0.0.1:11434). Set LLM_PROVIDER=ollama
#   manual   : no key needed
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:3b"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"

# --- Application configuration ----------------------------------------------

APP_FILES = ["app.py", "templates/index.html"]      # the agent may change these
READ_ONLY_FILES = ["tests/test_app.py", "requirements.txt"]  # specification
PUBLISH_FILES = APP_FILES

MQTT_HOST = "192.168.232.253"
MQTT_PORT = 1883
MQTT_TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

# Fill in after probing the broker so the model knows the real format
PAYLOAD_NOTES = (
    "Payload format is not confirmed yet. Accept JSON objects, JSON numbers "
    "or plain text, and display every field that is present."
)

DEPENDENCIES = ["Flask", "paho-mqtt", "pytest"]

GIT_REMOTE = "origin"
GIT_BRANCH = "main"

# Automated testing commands
SYNTAX_COMMAND = [sys.executable, "-m", "py_compile", "app.py", "tests/test_app.py"]
PYTEST_COMMAND = [sys.executable, "-m", "pytest", "-q", "tests"]
FLASK_CHECK = (
    "from app import create_app; "
    "c = create_app().test_client(); "
    "assert c.get('/').status_code == 200; "
    "assert c.get('/health').status_code == 200; "
    "assert c.get('/api/sensors').status_code == 200"
)

DEV_RULES = """\
You are extending a Flask + paho-mqtt real-time dashboard for an Arduino UNO R4 WiFi.
Rules:
- Keep the public API used by the tests: SensorStore, parse_payload, handle_message,
  create_mqtt_client, start_mqtt, create_app, TOPICS.
- Never connect to MQTT at import time or inside create_app(); only inside __main__.
- All shared data must be protected by a threading.Lock.
- Malformed messages must be counted and ignored, never raise.
- Unsupported topics must be ignored.
- The page must update itself (fetch /api/sensors) without manual refresh.
- Use only the libraries listed in project_context.md.
- Use the retrieved documentation as reference. Preserve existing functionality.
- Do not modify the tests.
"""

OUTPUT_FORMAT = """\
IMPORTANT - answer format. Reply ONLY with the complete new content of every
file you change. No explanations, no summaries. Use exactly this format:

FILE: templates/index.html
```html
<entire new file content>
```

Write the line "FILE: <path>" before each code block. Change only the files that
must change, but every file you output must be complete (never a fragment).
"""

DOCUMENTATION = {
    "MQTT with Python": [
        "https://pypi.org/project/paho-mqtt/",
        "https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html",
    ],
    "Flask": [
        "https://flask.palletsprojects.com/en/stable/quickstart/",
        "https://flask.palletsprojects.com/en/stable/patterns/javascript/",
        "https://flask.palletsprojects.com/en/stable/patterns/streaming/",
    ],
    "JSON processing": [
        "https://docs.python.org/3.12/library/json.html",
        "https://docs.python.org/3.12/tutorial/errors.html",
    ],
    "Concurrency and thread safety": [
        "https://docs.python.org/3.12/library/threading.html",
    ],
    "Real-time web visualization": [
        "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch",
        "https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events",
    ],
    "Automated testing": [
        "https://flask.palletsprojects.com/en/stable/testing/",
        "https://docs.pytest.org/en/stable/how-to/assert.html",
        "https://docs.pytest.org/en/stable/how-to/fixtures.html",
        "https://docs.pytest.org/en/stable/how-to/monkeypatch.html",
        "https://docs.python.org/3.12/library/unittest.mock.html",
    ],
}

os.chdir(Path(__file__).resolve().parent)


# ---------------------------------------------------------------------------
# Download documentation
# ---------------------------------------------------------------------------

def build_knowledge():

    records = []
    failed = []

    for subject, urls in DOCUMENTATION.items():
        for url in urls:

            print(f"Downloading [{subject}]:", url)

            try:
                response = requests.get(
                    url, timeout=60,
                    headers={"User-Agent": "Mozilla/5.0 (rag-agent)"}
                )
                response.raise_for_status()
            except requests.RequestException as error:
                print("  SKIPPED:", error)   # one bad URL must not stop indexing
                failed.append(url)
                continue

            soup = BeautifulSoup(response.content, "html.parser")  # bytes: avoids wrong-charset garbage (â, Â¶)

            for tag in soup.select("script, style, nav, header, footer"):
                tag.decompose()

            main = soup.find("main") or soup.body
            text = main.get_text(" ", strip=True)

            for i in range(0, len(text), CHUNK_SIZE - 200):   # 200 chars overlap
                records.append({
                    "subject": subject,
                    "source": url,
                    "text": text[i:i + CHUNK_SIZE],
                })

    DATABASE.write_text(json.dumps(records), encoding="utf-8")

    print("\nIndexed chunks:", len(records))
    for subject in DOCUMENTATION:
        count = sum(1 for r in records if r["subject"] == subject)
        print(f"  {subject}: {count} chunks")
    if failed:
        print("Skipped URLs:", *failed, sep="\n  ")


# ---------------------------------------------------------------------------
# Retrieval: BM25 ranking (no external services)
# ---------------------------------------------------------------------------

def tokenize(text):
    """Lowercase words; identifiers like reconnect_delay_set also give
    their parts (reconnect, delay, set) so natural queries match code."""
    tokens = []
    for word in re.findall(r"[A-Za-z0-9_]+", text.lower()):
        tokens.append(word)
        if "_" in word:
            tokens.extend(p for p in word.split("_") if p)
    return tokens


def search_knowledge(query, top_k=TOP_K, k1=1.5, b=0.75):
    """Return [(score, record), ...] ranked by BM25."""

    records = json.loads(DATABASE.read_text(encoding="utf-8"))

    docs = [Counter(tokenize(r["text"])) for r in records]
    lengths = [sum(d.values()) for d in docs]
    average = (sum(lengths) / len(lengths)) if lengths else 1.0

    n = len(docs)
    scores = [0.0] * n

    for term in set(tokenize(query)):
        containing = sum(1 for d in docs if term in d)
        if containing == 0:
            continue
        idf = math.log(1 + (n - containing + 0.5) / (containing + 0.5))
        for i, d in enumerate(docs):
            tf = d.get(term, 0)
            if tf:
                scores[i] += idf * tf * (k1 + 1) / (
                    tf + k1 * (1 - b + b * lengths[i] / average)
                )

    ranked = sorted(range(n), key=lambda i: scores[i], reverse=True)[:top_k]
    return [(scores[i], records[i]) for i in ranked if scores[i] > 0]


def retrieve(task):

    sections = ["# Retrieved Technical Documentation"]

    # the query mixes the task with fixed keywords of the project
    query = task + " mqtt flask json thread lock pytest"

    for score, record in search_knowledge(query):
        print(f"Retrieved: {record['subject']} | {record['source']} | {score:.2f}")
        sections.append("Source: " + record["source"] + "\n\n" + record["text"])

    CONTEXT.write_text("\n\n---\n\n".join(sections), encoding="utf-8")


def demo_retrieval(query):
    """Demonstration of successful retrieval."""

    if not DATABASE.exists():
        build_knowledge()

    print(f"\nQuery: {query}\n")

    results = search_knowledge(query)

    if not results:
        print("Nothing found.")

    for rank, (score, record) in enumerate(results, 1):
        print(f"{rank}. score={score:.2f}  [{record['subject']}]")
        print("   ", record["source"])
        print("   ", record["text"][:250].replace("\n", " "), "...\n")


# ---------------------------------------------------------------------------
# Project context
# ---------------------------------------------------------------------------

def write_project_context():

    PROJECT_CONTEXT.write_text(
        "# Project configuration\n\n"
        f"MQTT broker: {MQTT_HOST}:{MQTT_PORT}\n"
        "MQTT topics:\n"
        + "".join(f"- {t}\n" for t in MQTT_TOPICS)
        + f"\nPayload notes: {PAYLOAD_NOTES}\n"
        f"\nAllowed libraries: {', '.join(DEPENDENCIES)} and the Python standard library\n"
        f"Editable files: {', '.join(APP_FILES)}\n"
        "Test command: python -m pytest -q tests\n\n"
        "# Development rules\n\n" + DEV_RULES,
        encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Shell and testing
# ---------------------------------------------------------------------------

def run(command):

    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace"
    )

    output = result.stdout + result.stderr
    print(output)
    return result.returncode, output


def test_project():
    """Syntax -> unit tests -> Flask check. No broker or Arduino needed."""

    code, output = run(SYNTAX_COMMAND)
    if code != 0:
        return code, output

    code, output = run(PYTEST_COMMAND)
    if code != 0:
        return code, output

    return run([sys.executable, "-c", FLASK_CHECK])


# ---------------------------------------------------------------------------
# Code generation
# ---------------------------------------------------------------------------

def read_file(path):
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.exists() else "(file does not exist yet)"


def build_prompt(task, errors=None):

    parts = [
        PROJECT_CONTEXT.read_text(encoding="utf-8"),
        CONTEXT.read_text(encoding="utf-8"),
        "# Read-only files (do not change)",
    ]
    for path in READ_ONLY_FILES:
        parts.append(f"FILE: {path}\n```\n{read_file(path)}\n```")

    parts.append("# Current editable files")
    for path in APP_FILES:
        parts.append(f"FILE: {path}\n```\n{read_file(path)}\n```")

    parts.append("# Task\n" + task)

    if errors:
        parts.append("The previous attempt failed with these errors. Fix them:\n"
                     "```\n" + errors[-4000:] + "\n```")

    parts.append(OUTPUT_FORMAT)

    return "\n\n".join(parts)


def pick_provider():
    forced = os.environ.get("LLM_PROVIDER", "").lower()
    if forced:
        return forced
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("LLM_API_KEY"):
        return "openai"
    return "manual"


def call_llm(prompt):

    provider = pick_provider()
    print("LLM provider:", provider)

    if provider == "anthropic":
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": os.environ.get("LLM_MODEL", DEFAULT_ANTHROPIC_MODEL),
                "max_tokens": 16000,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=600,
        )
        response.raise_for_status()
        return "".join(b.get("text", "") for b in response.json()["content"])

    if provider == "openai":
        base = os.environ.get("LLM_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
        response = requests.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + os.environ["LLM_API_KEY"]},
            json={
                "model": os.environ["LLM_MODEL"],
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=600,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    if provider == "ollama":
        base = os.environ.get("OLLAMA_URL", DEFAULT_OLLAMA_URL).rstrip("/")
        response = requests.post(
            base + "/api/chat",
            json={
                "model": os.environ.get("LLM_MODEL", DEFAULT_OLLAMA_MODEL),
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                # the default context is too small for our prompt
                "options": {"num_ctx": 16384, "temperature": 0.2},
            },
            timeout=1800,
        )
        response.raise_for_status()
        return response.json()["message"]["content"]

    if provider != "manual":
        raise RuntimeError(f"Unknown LLM_PROVIDER: {provider!r} "
                           "(use anthropic, openai, ollama or manual)")

    # manual mode: the human carries the text to and from any chat assistant
    PROMPT_FILE.write_text(prompt, encoding="utf-8")
    REPLY_FILE.unlink(missing_ok=True)
    print(f"\n1. Open {PROMPT_FILE} and paste its whole content into an AI chat.")
    print(f"2. Save the reply as {REPLY_FILE}.")
    input("3. Press Enter here when the reply file is saved...")
    if not REPLY_FILE.exists():
        raise RuntimeError(f"{REPLY_FILE} was not found")
    return REPLY_FILE.read_text(encoding="utf-8")


REPLY_PATTERN = re.compile(
    r"FILE:\s*(\S+)\s*\n```[\w+-]*[ \t]*\n(.*?)\n[ \t]*```", re.DOTALL
)
FENCE_PATTERN = re.compile(r"```[\w+-]*[ \t]*\n(.*?)\n[ \t]*```", re.DOTALL)

FORMAT_HINT = (
    "Your previous reply did not follow the required format. Reply ONLY with "
    "'FILE: <path>' followed by a code block containing the COMPLETE new file."
)


INNER_FILE = re.compile(
    r"^\s*(?:#|//|<!--)?\s*FILE:\s*(\S+?)\s*(?:-->)?\s*\n", re.IGNORECASE
)


def match_app_file(name):
    name = name.strip("`*'\"<>")
    for path in APP_FILES:
        if name == path or Path(name).name == Path(path).name:
            return path
    return None


def extract_files(reply):
    """Return {path: content}. Understands: 'FILE: path' before a code block,
    'FILE: path' as the first line INSIDE the block, a block after a mention of
    the file name, or a guess from the code. Tolerates a missing closing fence."""

    found = {}

    for path, content in REPLY_PATTERN.findall(reply):
        path = match_app_file(path)
        if path:
            found[path] = content
    if found:
        return found

    blocks = [(m.start(), m.group(1)) for m in FENCE_PATTERN.finditer(reply)]
    if not blocks and "```" in reply:
        # unterminated block: take everything after the opening fence
        start = reply.index("```")
        body = reply[start:].split("\n", 1)[1] if "\n" in reply[start:] else ""
        blocks = [(start, body.rstrip().removesuffix("```").rstrip())]

    for start, code in blocks:
        best = None

        inner = INNER_FILE.match(code)
        if inner:
            best = match_app_file(inner.group(1))
            if best:
                code = code[inner.end():]

        if best is None:
            before = reply[max(0, start - 300):start]
            position = -1
            for path in APP_FILES:
                index = before.rfind(Path(path).name)
                if index > position:
                    best, position = path, index

        if best is None:
            head = code.lstrip().lower()
            if head.startswith(("<!doctype", "<html")):
                best = next((x for x in APP_FILES if x.endswith(".html")), None)
            elif "def create_app" in code:
                best = next((x for x in APP_FILES if x.endswith(".py")), None)

        if best:
            found[best] = code

    return found


def apply_reply(reply):
    """Write the files from the reply. Only APP_FILES may be changed, and a
    reply that is much shorter than the current file is rejected as a fragment."""

    written = []

    for path, content in extract_files(reply).items():

        target = Path(path)

        if target.exists():
            old = target.read_text(encoding="utf-8")
            if len(content) < 0.6 * len(old):
                print("Ignored (looks like a fragment, not a whole file):", path)
                continue

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content + "\n", encoding="utf-8", newline="\n")
        written.append(path)
        print("Updated:", path)

    return written


def generate_code(task, errors=None):

    reply = call_llm(build_prompt(task, errors))
    Path("llm_last_reply.md").write_text(reply, encoding="utf-8")
    if not extract_files(reply):
        print("\n--- model reply (first 800 characters) ---")
        print(reply[:800])
        print("--- full reply saved to llm_last_reply.md ---\n")

    return 0 if apply_reply(reply) else 1


# ---------------------------------------------------------------------------
# Main agent workflow
# ---------------------------------------------------------------------------

def main():

    if "--index" in sys.argv:
        build_knowledge()
        return

    if "--search" in sys.argv:
        position = sys.argv.index("--search")
        query = " ".join(sys.argv[position + 1:]) or input("Query: ")
        demo_retrieval(query)
        return

    code, status = run(["git", "status", "--porcelain", "--untracked-files=no"])

    if code != 0 or status.strip():
        print("Start with a clean Git working tree.")
        return

    if not DATABASE.exists():
        build_knowledge()

    write_project_context()

    print("\nChecking existing project...")

    code, output = test_project()

    if code != 0:
        answer = input("Existing checks fail. Let the agent try to fix them? (y/n): ")
        if answer.lower() != "y":
            return

    task = input("\nEnter development task: ")

    if not task.strip():
        return

    print("\nRetrieving documentation...")

    retrieve(task)

    errors = None

    for attempt in range(1, MAX_ATTEMPTS + 1):

        print(f"\nAttempt {attempt}/{MAX_ATTEMPTS}")

        if generate_code(task, errors) != 0:
            print("The reply contained no editable files; retrying.")
            errors = FORMAT_HINT
            continue

        code, output = test_project()

        if code == 0:
            print("\nAll automated checks passed.")
            break

        errors = output

    else:
        print("Maximum correction attempts reached.")
        print("Changes were not pushed to GitHub.")
        return

    publish = [p for p in PUBLISH_FILES if Path(p).exists()]

    run(["git", "diff", "--"] + publish)

    code, changes = run(["git", "status", "--porcelain", "--"] + publish)

    if code != 0 or not changes.strip():
        print("No changes to publish.")
        return

    # Human approval before publication
    answer = input("\nCommit and push changes to GitHub? (y/n): ")

    if answer.lower() != "y":
        print("Changes remain local.")
        return

    for command in [
        ["git", "add"] + publish,
        ["git", "commit", "-m", "RAG agent: " + task],
        ["git", "push", GIT_REMOTE, GIT_BRANCH],
    ]:
        code, output = run(command)

        if code != 0:
            print("Git operation failed.")
            return

    print("Code pushed successfully.")
    print("Jenkins will detect the repository update.")


if __name__ == "__main__":

    main()
