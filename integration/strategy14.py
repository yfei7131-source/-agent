"""Bounded dry scheduling. Only the selected next step can reach the controller."""
from integration.planner import ready

SPECIAL = frozenset({"geometry", "evidence", "process"})


def propose(workflow, history):
    """Rank legal continuations by when the requested special checks finish.

    The score counts positions, not elapsed time or engineering quality. Feedback
    is real for the prefix; future positions assume only successful transitions.
    """
    req = workflow["requires"]
    if workflow["action"] != "plan" or not req or len(req) > 8:
        raise ValueError("no bounded plan")
    remaining = set(req) - set(dict(history))
    focus = remaining & SPECIAL
    paths = []

    def extend(prefix):
        if len(prefix) == len(remaining):
            if prefix and prefix[-1] == "report":
                paths.append(tuple(prefix))
            return
        prior = history + [[step, "done"] for step in prefix]
        for step in ready(workflow, prior):
            if step != "report" or len(prefix) + 1 == len(remaining):
                extend(prefix + [step])

    extend([])
    if not paths:
        raise ValueError("no legal continuation")
    # ready() is sorted. The first path is the original offline policy.
    base = paths[0]
    def score(path):
        return sum(path.index(step) + 1 for step in focus)
    best = min(paths, key=score)
    # No gain on one requested check at the expense of another.
    safe = [path for path in paths if all(path.index(k) <= base.index(k) for k in focus)]
    if best not in safe:
        best = min(safe, key=score)
    return {
        "order": list(best), "reference": list(base), "candidates": len(paths),
        "positionsSaved": score(base) - score(best), "release": False,
    }
