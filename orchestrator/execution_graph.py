"""Persist independent model calls for a single gateway phase."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict


class PhaseUnavailable(OSError):
    """The model call can be resumed because it produced no usable reply."""


class PhaseState(TypedDict, total=False):
    models: list[str]
    first: dict
    second: dict


def run_phase(
    database: Path,
    phase_key: str,
    models: tuple[str, ...],
    invoke: Callable[[str], dict],
) -> dict[str, dict]:
    """Run or resume a phase under the gateway's execution lane.

    The caller owns phase identity and must include the run, stage and exact
    inputs in its key. Keep only one invocation of a key in flight. Model
    prompts stay with the callback, and SQLite holds model IDs and replies.
    An unfinished model call may execute again after a failure. Its completed
    sibling and any finished phase are read from the checkpoint.
    """
    if not isinstance(phase_key, str) or not phase_key.strip():
        raise ValueError("A phase identity is required")
    if not 1 <= len(models) <= 2 or any(
        not isinstance(model, str) or not model.strip() for model in models
    ) or len(set(models)) != len(models):
        raise ValueError("A phase requires one or two distinct model IDs")

    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, START, StateGraph
    from langsmith import tracing_context

    def call_node(model, result_key):
        def call(_state):
            result = invoke(model)
            if not isinstance(result, dict):
                raise TypeError("A model result must be a JSON object")
            if result.get("status") == "degraded":
                phase = result.get("phase", "model request")
                error = result.get("error", "unknown error")
                elapsed = result.get("seconds")
                duration = f" after {elapsed:.1f}s" if isinstance(elapsed, (int, float)) else ""
                raise PhaseUnavailable(f"{model} did not return a usable response ({phase}: {error}{duration})")
            return {result_key: json.loads(json.dumps(result, allow_nan=False))}

        return call

    keys = ("first", "second")[: len(models)]
    builder = StateGraph(PhaseState)
    for model, key in zip(models, keys):
        name = f"call_{key}"
        builder.add_node(name, call_node(model, key))
        builder.add_edge(START, name)
        builder.add_edge(name, END)

    database = Path(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    config = {"configurable": {"thread_id": f"pair-phase-v1:{phase_key}"}}
    model_ids = list(models)
    with tracing_context(enabled=False), SqliteSaver.from_conn_string(str(database)) as saver:
        graph = builder.compile(checkpointer=saver)
        checkpoint = graph.get_state(config)
        if not checkpoint.values:
            result = graph.invoke({"models": model_ids}, config, durability="sync")
        else:
            if checkpoint.values.get("models") != model_ids:
                raise ValueError("The phase already has a different model assignment")
            result = graph.invoke(None, config, durability="sync") if checkpoint.next else checkpoint.values
    return {model: result[key] for model, key in zip(models, keys)}
