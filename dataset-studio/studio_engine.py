"""Compatibility boundary for the retired Studio replay engine.

Studio reviews local capture evidence and validates target JSON. Execution and
expert corrections belong to the original conversation in GraphMine.
"""

class EngineUnavailable(RuntimeError):
    pass


class Engine:
    available = False
    error = "Studio is offline. Run corrected plans in the same GraphMine conversation using Edit plan."

    def __init__(self, repo):
        self.repo = repo

    def status(self):
        return {"available": False, "graphmine": False, "error": self.error}

    def build(self, *args, **kwargs):
        raise EngineUnavailable(self.error)

    def inspect_graph(self, *args, **kwargs):
        raise EngineUnavailable(self.error)
