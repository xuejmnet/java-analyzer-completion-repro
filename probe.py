#!/usr/bin/env python3
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

root = Path(__file__).resolve().parent
source = root / "src/main/java/repro/Repro.java"
binary = sys.argv[1] if len(sys.argv) > 1 else "java-analyzer"
root_uri = "file://" + quote(str(root))
uri = "file://" + quote(str(source))
env = os.environ.copy()
env["JA_LOG"] = "info"
process = subprocess.Popen(
    [binary, "lsp"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,
    cwd=root,
    env=env,
)


def send(message):
    body = json.dumps(message).encode()
    process.stdin.write(b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
    process.stdin.flush()


def notify(method, params):
    send({"jsonrpc": "2.0", "method": method, "params": params})


def read():
    headers = {}
    while True:
        line = process.stdout.readline()
        if not line:
            raise RuntimeError("java-analyzer exited: " + str(process.poll()))
        if line in (b"\r\n", b"\n"):
            break
        key, value = line.decode().split(":", 1)
        headers[key.lower()] = value.strip()
    return json.loads(process.stdout.read(int(headers["content-length"])))


def request(request_id, method, params, timeout=60):
    send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready, _, _ = select.select([process.stdout], [], [], 1)
        if not ready:
            continue
        message = read()
        if message.get("id") == request_id and "method" not in message:
            if "error" in message:
                raise RuntimeError(message["error"])
            return message.get("result")
        if "id" in message and "method" in message:
            result = None
            if message["method"] == "workspace/configuration":
                result = [{} for _ in message["params"]["items"]]
            elif message["method"] == "workspace/workspaceFolders":
                result = [{"uri": root_uri, "name": root.name}]
            send({"jsonrpc": "2.0", "id": message["id"], "result": result})
    raise TimeoutError(method)


probe_source = source.read_text().replace(".where(user -> {\n        });", ".;")
if probe_source == source.read_text():
    raise RuntimeError("Could not create the completion probe source")


def completion(request_id, line_number):
    lines = probe_source.splitlines()
    character = lines[line_number].index(".;") + 1
    return request(request_id, "textDocument/completion", {
        "textDocument": {"uri": uri},
        "position": {"line": line_number, "character": character},
        "context": {"triggerKind": 2, "triggerCharacter": "."},
    })


def labels(result):
    items = result.get("items", []) if isinstance(result, dict) else (result or [])
    return [item.get("label", "") for item in items]


try:
    options = {}
    if os.environ.get("JAVA_HOME"):
        options["jdkHome"] = os.environ["JAVA_HOME"]
    maven = {}
    for env_name, option_name in [
        ("MAVEN_HOME", "home"),
        ("MAVEN_SETTINGS", "settings"),
        ("MAVEN_LOCAL_REPOSITORY", "localRepository"),
    ]:
        if os.environ.get(env_name):
            maven[option_name] = os.environ[env_name]
    if maven:
        options["maven"] = maven
    initialized = request(1, "initialize", {
        "processId": None,
        "rootUri": root_uri,
        "workspaceFolders": [{"uri": root_uri, "name": root.name}],
        "capabilities": {
            "workspace": {"workspaceFolders": True, "configuration": True},
            "textDocument": {"completion": {"completionItem": {"snippetSupport": False}}},
        },
        "initializationOptions": options,
    })
    print("Server:", initialized.get("serverInfo"))
    notify("initialized", {})
    time.sleep(3)
    notify("textDocument/didOpen", {
        "textDocument": {
            "uri": uri,
            "languageId": "java",
            "version": 1,
            "text": probe_source,
        },
    })
    lines = probe_source.splitlines()
    implicit_line = next(i for i, line in enumerate(lines) if "client.queryable(User.class).;" in line)
    explicit_line = next(i for i, line in enumerate(lines) if "client.<UserProxy, User>queryable" in line)
    implicit = labels(completion(2, implicit_line))
    explicit = labels(completion(3, explicit_line))
    print("Implicit:", len(implicit), "where offered:", "where" in implicit)
    print("Explicit witness:", len(explicit), "where offered:", "where" in explicit)
    request(4, "shutdown", {}, timeout=5)
    notify("exit", {})
    process.wait(timeout=3)
finally:
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)
