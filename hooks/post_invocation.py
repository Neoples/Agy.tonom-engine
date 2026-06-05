#!/usr/bin/env python3
"""PostInvocation Hook — Model çağrısı ve tool çalışmaları bittikten SONRA ateşlenir.

Backend'e bildirir. terminationBehavior ile ajanı durdurabilir.
"""

import json
import sys
import urllib.request
import urllib.error

BACKEND_URL = "http://localhost:8765/api/hook/post_invocation"


def main():
    try:
        raw = sys.stdin.read()
        input_data = json.loads(raw) if raw.strip() else {}
    except Exception:
        print(json.dumps({}))
        return

    payload = {
        "conversationId": input_data.get("conversationId", ""),
        "invocationNum": input_data.get("invocationNum", 0),
        "initialNumSteps": input_data.get("initialNumSteps", 0),
    }

    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            BACKEND_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        resp = urllib.request.urlopen(req, timeout=5)
        result = json.loads(resp.read().decode('utf-8'))

        # Backend terminationBehavior belirleyebilir
        output = {}
        if result.get("terminationBehavior"):
            output["terminationBehavior"] = result["terminationBehavior"]
        if result.get("injectSteps"):
            output["injectSteps"] = result["injectSteps"]

        print(json.dumps(output))

    except Exception:
        print(json.dumps({}))


if __name__ == "__main__":
    main()
