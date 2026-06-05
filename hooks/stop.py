#!/usr/bin/env python3
"""Stop Hook — Ajan durmak istediğinde ateşlenir.

Backend'e danışır: devam mı etsin, dursun mu?
"continue" dönerse ajan çalışmaya devam eder.
Başka bir değer dönerse (veya boş) ajan durur.
"""

import json
import sys
import urllib.request
import urllib.error

BACKEND_URL = "http://localhost:8765/api/hook/stop"


def main():
    try:
        raw = sys.stdin.read()
        input_data = json.loads(raw) if raw.strip() else {}
    except Exception:
        print(json.dumps({}))
        return

    payload = {
        "conversationId": input_data.get("conversationId", ""),
        "executionNum": input_data.get("executionNum", 0),
        "terminationReason": input_data.get("terminationReason", ""),
        "error": input_data.get("error", ""),
        "fullyIdle": input_data.get("fullyIdle", False),
    }

    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            BACKEND_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read().decode('utf-8'))

        # Backend "continue" dönerse ajan devam eder
        output = {}
        if result.get("decision") == "continue":
            output["decision"] = "continue"
            if result.get("reason"):
                output["reason"] = result["reason"]
        # Aksi halde boş döndür → ajan durur

        print(json.dumps(output))

    except Exception:
        # Backend kapalı → ajan durmasına izin ver
        print(json.dumps({}))


if __name__ == "__main__":
    main()
