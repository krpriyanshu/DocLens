"""Check a running demo server from the outside. Standard library only.

python scripts/smoke_demo.py http://localhost:8000          # also sends one live question
python scripts/smoke_demo.py https://... --no-live          # spends no model quota
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def call(url: str, body: dict | None = None) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def wait_until_awake(base: str, limit_s: float = 300) -> float:
    started = time.monotonic()
    while time.monotonic() - started < limit_s:
        try:
            if call(f"{base}/api/health")[0] == 200:
                return time.monotonic() - started
        except (OSError, ValueError):  # not listening yet, or the host's own "starting" page
            pass
        time.sleep(1)
    raise SystemExit(f"No answer from {base} in {limit_s:.0f} s")


def main() -> None:
    base = sys.argv[1].rstrip("/")
    print(f"awake after {wait_until_awake(base):.0f} s")

    status, docs = call(f"{base}/api/documents")
    assert status == 200 and len(docs) == 3 and all(d["is_demo"] and d["status"] == "ready" for d in docs)
    for doc in docs:
        _, examples = call(f"{base}/api/documents/{doc['id']}/examples")
        assert examples, doc
        for question in (e["question"] for e in examples):
            for pipeline in ("A", "B", "agent"):
                body = {"document_id": doc["id"], "question": question, "pipeline": pipeline}
                status, reply = call(f"{base}/api/query", body)
                assert status == 200 and reply["usage"]["cached"], (question, pipeline, reply)
        print(f"{doc['title']}: {len(examples)} examples answered")

    status, _ = call(f"{base}/api/documents", {})
    assert status == 403, "uploads must be refused"

    if "--no-live" not in sys.argv:
        for doc in docs:  # loads the embedding model and every report's keyword index
            started = time.monotonic()
            body = {
                "document_id": doc["id"],
                "question": "How did revenue change this year?",
                "pipeline": "B",
            }
            status, reply = call(f"{base}/api/query", body)
            no_key = status == 502 and "No API key" in reply["detail"]  # searched, but CI has no keys
            assert status == 200 or no_key, (status, reply)
            print(f"live question on {doc['title']}: {status} in {time.monotonic() - started:.1f} s")
    print("OK")


if __name__ == "__main__":
    main()
