"""Optional candidate subprocess using a locally hosted chat-completions model."""

import argparse
from http.client import HTTPConnection
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from candidate_worker import Channel
from substrate.learn import ModelReply, hybrid_candidate, model_candidate


def local_model(port, name, max_output):
    def invoke(prompt):
        connection = HTTPConnection("127.0.0.1", port, timeout=90)
        try:
            connection.request("POST", "/v1/chat/completions", json.dumps({
                "model": name, "temperature": 0, "max_tokens": max_output,
                "messages": [{"role": "user", "content": prompt}],
            }), {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Local model returned HTTP {response.status}")
            body = json.loads(response.read(2_000_001))
            usage = body["usage"]
            try:
                action = json.loads(body["choices"][0]["message"]["content"])
            except (ValueError, TypeError):
                action = {}
            return ModelReply(action if isinstance(action, dict) else {},
                              usage["prompt_tokens"], usage["completion_tokens"])
        finally:
            connection.close()
    return invoke


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("model")
    parser.add_argument("max_calls", type=int)
    parser.add_argument("max_output", type=int)
    args = parser.parse_args()
    public = json.loads(sys.stdin.readline())
    channel = Channel()
    learner = hybrid_candidate if public["mode"] == "hybrid" else model_candidate
    learner(channel, public, local_model(args.port, args.model, args.max_output), args.max_calls)
    channel.exchange({"op": "done", "recipe": None})


if __name__ == "__main__":
    main()
