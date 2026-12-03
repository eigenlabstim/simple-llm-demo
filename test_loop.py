"""Loop logic without a browser or a live model: the transcript grows the way the UI claims it does.

Run:  python test_loop.py
"""

import asyncio
import json
from typing import Any, Dict, List

import loop
from transcript import Turn
from tools import build_tool_schema, execute


class FakeClient:
    """Answers from a scripted list so the loop's bookkeeping can be checked on its own."""

    def __init__(self, responses: List[Dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.model = "fake"
        self.base_url = "http://fake/v1"

    def build_payload(self, messages: List[Dict[str, Any]], tools=None, model=None,
                      reasoning_effort=None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"model": model or self.model, "messages": messages, "temperature": 0.2}
        if reasoning_effort is not None and reasoning_effort != "":
            payload["reasoning_effort"] = reasoning_effort
        if tools:
            payload["tools"] = tools
        return payload

    async def chat(self, messages: List[Dict[str, Any]], tools=None, *, label: str = "",
                   model=None, reasoning_effort=None) -> Dict[str, Any]:
        reply = self.responses.pop(0)
        return {
            "ok": True,
            "payload": self.build_payload(messages, tools, model=model, reasoning_effort=reasoning_effort),
            "message": reply,
            "content": reply.get("content", ""),
            "tool_calls": reply.get("tool_calls", []),
            "finish_reason": "tool_calls" if reply.get("tool_calls") else "stop",
            "usage": {},
            "elapsed": 0.0,
            "model": model or self.model,
        }


def check(condition: bool, what: str) -> None:
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        raise SystemExit(1)


async def main() -> None:
    schema = build_tool_schema("calculator", "Evaluate a mathematical expression.")
    tool_call = {"id": "call_1", "type": "function",
                 "function": {"name": "calculator", "arguments": json.dumps({"expression": "6.022e23 * 1.602e-19"})}}

    client = FakeClient([
        {"role": "assistant", "content": "", "tool_calls": [tool_call]},
        {"role": "assistant", "content": "The result is 96472.44."},
    ])
    turns = [Turn(role="user", content="Multiply Avogadro's number by the elementary charge.")]
    steps: List[loop.Step] = []

    outcome = await loop.run_loop(client, "You have a calculator tool.", turns,
                                  tools=[schema], max_iterations=5, executor=execute,
                                  on_step=steps.append)

    check(outcome["ok"] and outcome["stopped"] == "answer", "loop stops when the model answers in text")
    check([t.role for t in turns] == ["user", "assistant", "tool", "assistant"],
          f"transcript grew to the right shape: {[t.role for t in turns]}")
    check(turns[2].content == "96472.44", f"tool result landed in the transcript: {turns[2].content}")
    check([s.kind for s in steps] == ["request", "assistant", "tool", "request", "assistant"],
          f"trace recorded both iterations: {[s.kind for s in steps]}")

    second_request = [s for s in steps if s.kind == "request"][1]
    check(len(second_request.payload["messages"]) == 4,
          f"the second request re-sent the whole history: {len(second_request.payload['messages'])} messages")
    check(second_request.payload["messages"][3].get("tool_call_id") == "call_1",
          "the tool result carries the tool_call_id the model asked for")
    check("tools" in second_request.payload, "the tool definition is still in the second request")

    # The model travels with the request: the caller names the model for its tab, and both the payload
    # and the answer note carry it. Without one, the client's own default is used.
    tab_model = FakeClient([{"role": "assistant", "content": "answered"}])
    recorded: List[loop.Step] = []
    answered_turns = [Turn(role="user", content="go")]
    answered = await loop.run_loop(tab_model, "system", answered_turns,
                                   max_iterations=1, executor=execute, on_step=recorded.append,
                                   model="small")
    check(recorded[0].payload["model"] == "small",
          f"the tab's model is the one sent: {recorded[0].payload['model']}")
    check("small" in answered_turns[1].note,
          f"the answer line names the model that answered: {answered_turns[1].note}")
    check(steps[0].payload["model"] == client.model,
          f"with no model given, the client default is used: {steps[0].payload['model']}")

    # One executor now serves several tools, so the loop has to pass the name as well as the arguments.
    ran: List[str] = []

    def name_taking_executor(name: str, arguments: str) -> str:
        ran.append(name)
        return "ran"

    dispatch_turns = [Turn(role="user", content="read notes.txt")]
    await loop.run_loop(FakeClient([{"role": "assistant", "content": "", "tool_calls": [tool_call]},
                                    {"role": "assistant", "content": "done"}]),
                        "system", dispatch_turns, tools=[schema], max_iterations=2,
                        executor=name_taking_executor)
    check(ran == ["calculator"], f"the executor is told which tool to run: {ran}")
    check(dispatch_turns[2].name == "calculator",
          f"the tool turn records the tool it came from: {dispatch_turns[2].name}")

    # Editing a past message is the demo's point: the next payload reflects it.
    turns[1].content = "I changed this answer"
    turns[1].edited = True
    rebuilt = [{"role": "system", "content": "You have a calculator tool."}] + [t.as_message() for t in turns]
    check(rebuilt[2]["content"] == "I changed this answer", "an edit to a past message shows up in the next payload")

    # A model that keeps calling tools hits the cap instead of running forever.
    looping = FakeClient([{"role": "assistant", "content": "", "tool_calls": [tool_call]}] * 10)
    runaway: List[Turn] = [Turn(role="user", content="keep going")]
    stopped = await loop.run_loop(looping, "system", runaway, tools=[schema], max_iterations=3,
                                  executor=execute)
    check(stopped["stopped"] == "max_iterations", f"the loop respects max_iterations: {stopped['stopped']}")
    check(len(runaway) == 1 + 3 + 3, f"three iterations produced the user turn + 3 assistant + 3 tool: {len(runaway)}")

    # A tool that takes a whole file body keeps the trace line readable; the full arguments stay in the
    # transcript card.
    long_call = json.dumps({"name": "notes.txt", "contents": "x" * 200})
    check(loop.short_arguments(long_call).endswith("...") and len(loop.short_arguments(long_call)) <= 123,
          f"a long argument is shortened in the trace: {loop.short_arguments(long_call)[:40]}...")
    short_call = json.dumps({"expression": "2**256"})
    check(loop.short_arguments(short_call) == short_call, f"a short argument is left whole: {short_call}")

    # Tool off: no tool definition in the payload, and the loop runs once.
    off = FakeClient([{"role": "assistant", "content": "I guessed 96000."}])
    turns_off = [Turn(role="user", content="Multiply 6.022e23 by 1.602e-19.")]
    outcome_off = await loop.run_loop(off, "system", turns_off, tools=None, max_iterations=4, executor=execute)
    check([s.kind for s in outcome_off["steps"]] == ["request", "assistant"], "with the tool off, one iteration")
    check("tools" not in outcome_off["steps"][0].payload, "with the tool off, no tools in the payload")

    # The effort has to reach the payload the trace card shows as well as the request. It has to be checked
    # against None and "" rather than truthiness, so a numeric 0 - the other way of spelling no thinking -
    # would survive if the .env ever went back to it.
    effort = FakeClient([{"role": "assistant", "content": "answered"}])
    effort_turns = [Turn(role="user", content="go")]
    effort_outcome = await loop.run_loop(effort, "system", effort_turns, max_iterations=1, executor=execute,
                                         reasoning_effort="none")
    check(effort_outcome["steps"][0].payload.get("reasoning_effort") == "none",
          "reasoning_effort none reaches the payload the trace shows")
    plain = FakeClient([{"role": "assistant", "content": "answered"}])
    plain_outcome = await loop.run_loop(plain, "system", [Turn(role="user", content="go")], max_iterations=1,
                                        executor=execute)
    check("reasoning_effort" not in plain_outcome["steps"][0].payload,
          "a panel that sets no effort sends the plain request, so the comparison stays clean")

    print("\nall checks passed")


asyncio.run(main())
