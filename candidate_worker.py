"""Built-in isolated-process entry point for the declarative candidate protocol."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from substrate.learn import classical, reuse


class Channel:
    def __init__(self):
        self.pending_work = 0

    def exchange(self, request):
        request["candidate_work"] = self.pending_work
        self.pending_work = 0
        print(json.dumps(request, separators=(",", ":")), flush=True)
        response = sys.stdin.readline()
        if not response:
            raise EOFError("Evaluator closed the candidate channel")
        return json.loads(response)

    def work(self, steps):
        self.pending_work += steps

    def membership(self, trace, input_tokens=None, output_tokens=None):
        request = {"op": "membership", "trace": list(trace)}
        if input_tokens is not None or output_tokens is not None:
            request["model_usage"] = {"input_tokens": input_tokens, "output_tokens": output_tokens}
        return tuple(self.exchange(request)["outputs"])

    def propose(self, machine, input_tokens=None, output_tokens=None):
        request = {"op": "propose", "machine": machine}
        if input_tokens is not None or output_tokens is not None:
            request["model_usage"] = {"input_tokens": input_tokens, "output_tokens": output_tokens}
        return self.exchange(request)


def main():
    public = json.loads(sys.stdin.readline())
    channel = Channel()
    if public["mode"] == "reuse":
        recipe = reuse(channel, public["contract"], public["library"], public["operators"])
    else:
        recipe = classical(channel, public["contract"])
    channel.exchange({"op": "done", "recipe": recipe})


if __name__ == "__main__":
    main()
