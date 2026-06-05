#!/usr/bin/env python3
"""PostToolUse Hook — Tool bittikten SONRA ateşlenir.

Sonucu backend'e bildirir (loglama amaçlı). Engelleme yapmaz.
Resmi şema: stepIdx, error, conversationId, workspacePaths
"""

import json
import sys
import urllib.request
import urllib.error

BACKEND_URL = "http://localhost:8765/api/hook/post_tool_use"


def main():
    try:
        raw = sys.stdin.read()
        input_data = json.loads(raw) if raw.strip() else {}
    except Exception:
        print(json.dumps({}))
        return

    payload = {
        "conversationId": input_data.get("conversationId", ""),
        "stepIdx": input_data.get("stepIdx", 0),
        "error": input_data.get("error", ""),
    }

    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            BACKEND_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass  # Loglama — hata olursa sessizce geç

    # Resmi şema: boş JSON döndür
    print(json.dumps({}))


if __name__ == "__main__":
    main()

