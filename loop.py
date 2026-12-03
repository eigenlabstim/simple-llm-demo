"""The agent loop, kept apart from the UI so it can be read and tested on its own.

One iteration: build the messages from the current transcript, ask the model, and if the
model asked for a tool, run it and put the result back in the transcript. Repeat until the
model answers in text, or until the iteration cap is reached.

The transcript is passed in as a list of Turn objects and grows inside the loop. That is the
point of the whole demo: every request re-sends the entire history, so an edit made three
turns ago changes what the model sees now.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from llm import LLMClient, debug_print
from transcript import Turn


@dataclass
class Step:
    """One line of the loop trace: what was sent, what came back, what the tool returned."""

    iteration: int
    kind: str                                   # request | assistant | tool
    detail: str
    payload: Optional[Dict[str, Any]] = None


# A tool that takes a whole file body would put thousands of characters on one trace line. The full
# arguments are still in the transcript card; the trace only needs enough to see what was asked.
MAX_ARGUMENTS_IN_TRACE = 120


def short_arguments(arguments: Any) -> str:
    text = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return text if len(text) <= MAX_ARGUMENTS_IN_TRACE else text[:MAX_ARGUMENTS_IN_TRACE] + "..."


def compact(messages: List[Dict[str, Any]]) -> str:
    """The shape of the message array on one line, so you can watch it grow."""
    parts = []
    for message in messages:
        label = message.get("role", "?")
        if message.get("tool_calls"):
            label += "[tool_calls]"
        parts.append(label)
    return " -> ".join(parts)


def usage_note(result: Dict[str, Any]) -> str:
    usage = result.get("usage") or {}
    note = f"finish_reason={result.get('finish_reason')} - {result.get('model', '?')} - {result.get('elapsed', 0):.2f}s"
    if usage:
        note += f" - {usage.get('prompt_tokens', '?')} in / {usage.get('completion_tokens', '?')} out"
    return note


async def run_loop(client: LLMClient, system_prompt: str, turns: List[Turn], *,
                   tools: Optional[List[Dict[str, Any]]] = None, max_iterations: int = 1,
                   executor: Optional[Callable[[Any], str]] = None,
                   on_turn: Optional[Callable[[Turn], None]] = None,
                   on_step: Optional[Callable[[Step], None]] = None,
                   label: str = "loop", model: Optional[str] = None,
                   reasoning_effort: Optional[Any] = None) -> Dict[str, Any]:
    """Run the loop over `turns`, growing it in place. Returns how it stopped.

    `on_turn` and `on_step` are how the UI draws as the loop goes, so a three-iteration
    run shows up one card at a time instead of all at once at the end. `model` is the model this
    tab is configured to use; the client's default is used when it is not given. `reasoning_effort`
    is the field this panel sends, if it sends one - the same value goes into the payload the step card
    shows and into the request that goes out, so what is on screen is what is sent.
    """
    steps: List[Step] = []

    for iteration in range(1, max_iterations + 1):
        messages = [{"role": "system", "content": system_prompt}] + [turn.as_message() for turn in turns]
        payload = client.build_payload(messages, tools, model=model, reasoning_effort=reasoning_effort)
        step = Step(iteration, "request", compact(messages), payload)
        steps.append(step)
        if on_step:
            on_step(step)

        result = await client.chat(messages, tools, label=f"{label} iter {iteration}", model=model,
                                   reasoning_effort=reasoning_effort)
        if not result["ok"]:
            return {"ok": False, "error": result["error"], "steps": steps, "stopped": "error"}

        turn = Turn(role="assistant", content=result["content"],
                    tool_calls=result["tool_calls"], note=usage_note(result))
        turns.append(turn)
        step = Step(iteration, "assistant", turn.content or "(no text - only a tool call)")
        steps.append(step)
        if on_step:
            on_step(step)
        if on_turn:
            on_turn(turn)

        if not turn.tool_calls:
            return {"ok": True, "error": None, "steps": steps, "stopped": "answer"}

        for call in turn.tool_calls:
            function = call.get("function") or {}
            # The name travels with the arguments: one executor now serves several tools, and it has to
            # know which one the model asked for.
            name = function.get("name", "tool")
            arguments = function.get("arguments") or "{}"
            outcome = executor(name, arguments) if executor else "Error: no tool executor is set."
            debug_print("TOOL", f"{name}({arguments}) -> {outcome}")
            tool_turn = Turn(role="tool", content=outcome,
                             tool_call_id=call.get("id", ""),
                             name=name,
                             note="tool result")
            turns.append(tool_turn)
            step = Step(iteration, "tool", f"{name}({short_arguments(arguments)}) -> {outcome}")
            steps.append(step)
            if on_step:
                on_step(step)
            if on_turn:
                on_turn(tool_turn)

    return {"ok": True, "error": None, "steps": steps, "stopped": "max_iterations"}
