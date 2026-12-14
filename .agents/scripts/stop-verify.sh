#!/usr/bin/env bash
set -eu

export PATH="$HOME/.local/bin:$PATH"
repo="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
exec python3 -c '
import json
from pathlib import Path
import subprocess
import sys
import time

try:
    event = json.load(sys.stdin)
except (ValueError, OSError):
    event = {}

if (
    event.get("terminationReason") != "NO_TOOL_CALL"
    or event.get("fullyIdle") is False
    or event.get("continuationActive")
):
    print(json.dumps({"decision": "stop"}))
    sys.exit(0)

repo = Path(sys.argv[1])
python = "./.venv/bin/python" if (repo / ".venv/bin/python").is_file() else "python3"
commands = [
    [python, "-m", "compileall", "-q", "ai_engine", "technical", "server.py"],
    *[["node", "--check", str(path.relative_to(repo))] for path in sorted((repo / "frontend").glob("*.js"))],
    [python, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-q", "tests"],
]

deadline = time.monotonic() + 220
for command in commands:
    try:
        result = subprocess.run(
            command, cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=max(0.1, deadline - time.monotonic()), check=True,
        )
    except subprocess.CalledProcessError as error:
        details = "\n".join((error.stdout or "").splitlines()[-14:])
    except subprocess.TimeoutExpired:
        details = "Истёк лимит времени проверки."
    except OSError as error:
        details = str(error)
    else:
        continue

    cmd_str = " ".join(command)
    reason = f"Проверка RubleGuard завершилась с ошибкой: {cmd_str}\n{details}"
    print(json.dumps({"decision": "continue", "reason": reason}, ensure_ascii=False))
    sys.exit(0)

print(json.dumps({"decision": "stop"}))
' "$repo"
