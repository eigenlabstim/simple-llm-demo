"""End-to-end check of the UI wiring, driven without a browser.

Opens the page through NiceGUI's testing client, types into each tab's input, clicks Send, and
checks what the panel ended up with: the transcript, the loop trace, and the payload the wire
view shows. The model is replaced by a scripted stand-in, so these checks are about the app's
own bookkeeping, not about what a model happened to say.

Run:  python test_ui.py
"""

import asyncio
import json

import httpx2
from nicegui import core, ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import prepare_simulation

import app
import app_agent
import app_chat
import app_tool
import demo_ui
import settings

TOOL_CALL = {"id": "call_1", "type": "function",
            "function": {"name": "calculator", "arguments": json.dumps({"expression": "2**256"})}}
EXACT = "115792089237316195423570985008687907853269984665640564039457584007913129639936"

# One reply per call, in the order the tabs are driven below.
SCRIPT = [
    {"role": "assistant", "content": "Your favorite number is 42."},           # chat tab, first send
    {"role": "assistant", "content": "You said 7, so 7."},                    # chat tab, re-run after the edit
    {"role": "assistant", "content": "Answer from the Enter key."},            # chat tab, Enter keydown
    {"role": "assistant", "content": "", "tool_calls": [TOOL_CALL]},           # tools tab, iteration 1
    {"role": "assistant", "content": "Exactly " + EXACT + "."},                # tools tab, iteration 2
    {"role": "assistant", "content": "", "tool_calls": [TOOL_CALL]},           # agent tab, iteration 1
    {"role": "assistant", "content": "Exactly " + EXACT + "."},                # agent tab, iteration 2
    {"role": "assistant", "content": "About 1.16e77."},                        # accuracy demo, no tool
    {"role": "assistant", "content": "", "tool_calls": [TOOL_CALL]},           # accuracy demo, tool iteration 1
    {"role": "assistant", "content": "Exactly " + EXACT + "."},                # accuracy demo, tool iteration 2
]


class FakeClient:
    model, base_url = "fake", "http://fake/v1"

    def __init__(self) -> None:
        self.replies = list(SCRIPT)

    def build_payload(self, messages, tools=None, model=None, reasoning_effort=None):
        payload = {"model": model or self.model, "messages": messages, "temperature": 0.2}
        # Same rule as the real client: an effort of 0 is the point of the setting, so it cannot be tested
        # with truthiness.
        if reasoning_effort is not None and reasoning_effort != "":
            payload["reasoning_effort"] = reasoning_effort
        if tools:
            payload["tools"] = tools
        return payload

    async def chat(self, messages, tools=None, *, label="", model=None, reasoning_effort=None):
        reply = self.replies.pop(0)
        return {"ok": True, "payload": self.build_payload(messages, tools, model=model,
                                                          reasoning_effort=reasoning_effort), "message": reply,
                "content": reply.get("content", ""), "tool_calls": reply.get("tool_calls", []),
                "finish_reason": "tool_calls" if reply.get("tool_calls") else "stop",
                "usage": {"prompt_tokens": len(json.dumps(messages)) // 4, "completion_tokens": 12},
                "elapsed": 0.05, "model": model or self.model}

    async def check(self):
        return ["fake"]


FAKE = FakeClient()
PANELS = {}
# The panels come from demo_ui now, so this is the one patch point: app.py and every launch point build
# through it.
ORIGINAL_MAKE_PANELS = demo_ui.make_panels


def make_panels(state, client):
    panels = ORIGINAL_MAKE_PANELS(state, FAKE)
    PANELS.update(panels)
    return panels


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        raise SystemExit(1)


def has(el, needle: str) -> bool:
    return needle in list(el.classes)


def buttons_named(user: User, text: str):
    return sorted((b for b in user.find(ui.button).elements if b.text == text), key=lambda e: e.id)


def edited_badge(panel, card_index: int):
    """The 'edited' badge on one card, taken from that card's header row."""
    card = panel.transcript.default_slot.children[card_index]
    row = [child for child in card.default_slot.children if type(child).__name__ == "Row"][0]
    return [child for child in row.default_slot.children if type(child).__name__ == "Badge"][-1]


async def run_checks(user: User) -> None:
    # Creation order: chat input, tools input, accuracy question, agent input.
    # ui.textarea is a subclass of ui.input, so keep only the plain message inputs.
    inputs = sorted((e for e in user.find(ui.input).elements if type(e).__name__ == "Input"), key=lambda e: e.id)
    check(len(inputs) == 4, f"three tabs plus the accuracy demo have inputs: {len(inputs)}")
    send_buttons = buttons_named(user, "Send")
    rerun_buttons = buttons_named(user, "Re-run the loop")
    check(len(send_buttons) == 3, f"three Send buttons: {len(send_buttons)}")
    chat_input, tools_input, accuracy_input, agent_input = inputs

    def act(element) -> UserInteraction:
        return UserInteraction(user, {element}, None)

    # Tab 1: no tool, one iteration per send.
    act(chat_input).type("Remember my favorite number is 42.")
    act(send_buttons[0]).click()
    await asyncio.sleep(0.2)
    chat = PANELS["chat"]
    check([t.role for t in chat.turns] == ["user", "assistant"],
          f"chat tab recorded the exchange: {[t.role for t in chat.turns]}")
    check("tools" not in chat.payload(), "chat tab sends no tool definition")
    check(len(chat.transcript.default_slot.children) == 2,
          f"two cards rendered in the chat transcript: {len(chat.transcript.default_slot.children)}")

    # Every card has both views; the chatbot's answer starts on the rendered one, the text you typed
    # starts on the raw one.
    def parts(card):
        return {type(k).__name__: k for k in card.default_slot.children}

    assistant_parts = parts(chat.transcript.default_slot.children[1])
    user_parts = parts(chat.transcript.default_slot.children[0])
    check("Markdown" in assistant_parts and "Textarea" in assistant_parts,
          f"the assistant card shows the rendered answer and can still be edited: {sorted(assistant_parts)}")
    check("Markdown" in user_parts and "Textarea" in user_parts,
          f"the user card has both views too: {sorted(user_parts)}")
    check(assistant_parts["Markdown"].visible and not assistant_parts["Textarea"].visible,
          "the assistant card starts on the rendered view")
    check(not user_parts["Markdown"].visible and user_parts["Textarea"].visible,
          "the user card starts on the raw text")

    # Editing a past message marks the card, redraws the rendered answer and rebuilds the payload.
    turn = chat.turns[1]
    badge = edited_badge(chat, 1)
    chat.mark_edited(turn, "Actually my favorite number is 7.", badge, assistant_parts["Markdown"])
    check(turn.edited and getattr(badge, "visible", False), "the edited badge shows on the card")
    check("favorite number is 7" in chat.wire.content, "the wire view rebuilds from the edited transcript")
    check("favorite number is 7" in chat.message_code.content,
          "the JSON on the message sub-tab is rebuilt from the edit as well")
    check("7" in assistant_parts["Markdown"].content,
          f"the rendered answer follows the edit: {assistant_parts['Markdown'].content}")

    # The model writes math in LaTeX, which markdown shows as text; the card converts it.
    chat.mark_edited(turn, "$1 \\times 10^{23}$ atoms", badge, assistant_parts["Markdown"])
    check("10²³" in assistant_parts["Markdown"].content,
          f"the rendered card shows the math as text: {assistant_parts['Markdown'].content}")

    # Re-running the loop sends the edited history and appends the new answer.
    act(rerun_buttons[0]).click()
    await asyncio.sleep(0.2)
    check([t.role for t in chat.turns] == ["user", "assistant", "assistant"],
          f"re-running appended a second answer: {[t.role for t in chat.turns]}")
    check(chat.turns[2].content == "You said 7, so 7.",
          f"the new answer came from the edited history: {chat.turns[2].content}")

    # Enter in the input sends, the same as the button.
    act(chat_input).trigger("keydown", {"key": "Enter"})
    await asyncio.sleep(0.2)
    check([t.role for t in chat.turns] == ["user", "assistant", "assistant", "user", "assistant"],
          f"Enter sent the message: {[t.role for t in chat.turns]}")

    # Every tab now has a trace column on its message sub-tab, so the chat tab records its own
    # iterations: three sends, one request card and one answer card each.
    check(all(p.trace is not None for p in PANELS.values()), "every tab has a trace column")
    check(len(chat.trace.default_slot.children) == 6,
          f"the chat trace drew the three iterations: {len(chat.trace.default_slot.children)}")

    # Tab 2: the tool is on, so the loop runs twice and the tool result lands in the transcript.
    act(tools_input).type("What is 2**256?")
    act(send_buttons[1]).click()
    await asyncio.sleep(0.2)
    tools = PANELS["tools"]
    check([t.role for t in tools.turns] == ["user", "assistant", "tool", "assistant"],
          f"tool tab transcript: {[t.role for t in tools.turns]}")
    check(tools.turns[2].content == EXACT, f"tool result is the exact integer: {tools.turns[2].content[:24]}...")
    check("tools" in tools.payload(), "tool tab sends the tool definition")

    # This run puts one card of each filled role on screen, so the card that was built for a turn carries
    # that turn's colour.
    cards = tools.transcript.default_slot.children
    check(all(has(c, f"fill-{turn.role}") for c, turn in zip(cards, tools.turns)),
          f"each card is filled with the colour of its role: {[sorted(c.classes) for c in cards]}")

    # The tool call JSON is inside a card, so it reads black with the rest of the card. The payload block
    # in the left column is not inside a fill, so its code colours are untouched.
    call_card = cards[1]
    blocks = [k for k in call_card.default_slot.children if has(k, "code-block")]
    check(bool(blocks) and has(call_card, "fill-assistant"),
          f"the tool call JSON sits on a filled card: {len(blocks)} block(s)")
    check(has(tools.wire, "code-block") and not has(tools.wire, "fill"),
          "the payload block in the left column stays unfilled, so its colours stay")

    # Only the tool panel sends a reasoning_effort, so the other two stay the plain request to compare
    # against. The value is the word "none", the one that means no thinking.
    check(tools.reasoning_effort == settings.LLM_REASONING_EFFORT,
          f"the tool panel carries the value from the .env: {settings.LLM_REASONING_EFFORT!r}")
    check(tools.payload().get("reasoning_effort") == "none",
          f"the request body the wire view shows lists it: {tools.payload()}")
    check("reasoning_effort" in tools.wire.content, "the wire view shows the field, not just the code")
    # `agent` is bound later, when tab 3 is driven, so read it out of PANELS here.
    check("reasoning_effort" not in chat.payload(), "the chat panel sends the plain request")
    check("reasoning_effort" not in PANELS["agent"].payload(), "the agent panel sends the plain request")

    # Tab 3: the loop trace records one card per step.
    act(agent_input).type("Work out 2**256 in two calculator calls.")
    act(send_buttons[2]).click()
    await asyncio.sleep(0.2)
    agent = PANELS["agent"]
    check([t.role for t in agent.turns] == ["user", "assistant", "tool", "assistant"],
          f"agent tab transcript: {[t.role for t in agent.turns]}")
    steps = len(agent.trace.default_slot.children)
    check(steps == 5, f"loop trace drew 5 step cards (request, assistant, tool, request, assistant): {steps}")

    # Which tools each tab can ask for. Tab 2 keeps the calculator alone so the accuracy demo compares
    # one tool against none; tab 3 gets the file tools as well.
    check(tools.tool_names == ["calculator"], f"tab 2 lists one tool: {tools.tool_names}")
    check(agent.tool_names == ["calculator", "list_files", "read_file", "write_file"],
          f"tab 3 lists the file tools too: {agent.tool_names}")
    listed = [t["function"]["name"] for t in agent.payload().get("tools", [])]
    check(listed == agent.tool_names, f"tab 3's payload lists all four: {listed}")

    # Editing a description changes that tool only, and both tabs that share it see the same text.
    demo_ui.set_tool_description(agent, "read_file", "read only the first line of a file")
    read_line = [t["function"] for t in agent.payload()["tools"] if t["function"]["name"] == "read_file"][0]
    check(read_line["description"] == "read only the first line of a file",
          f"the edited description is what goes out: {read_line['description']}")
    check(read_line["parameters"]["required"] == ["name"],
          f"the parameters stay the same: {read_line['parameters']['required']}")
    check(tools.payload()["tools"][0]["function"]["description"] == tools.state.tool_descriptions["calculator"],
          "tab 2 sends the shared calculator description")

    agent.set_tool(False)
    check("tools" not in agent.payload(), "tool off on tab 3 drops all four tools from the payload")
    agent.set_tool(True)

    # The accuracy demo runs the same question both ways.
    act(accuracy_input).type("What is 2**256?")
    act(buttons_named(user, "Run the comparison")[0]).click()
    await asyncio.sleep(0.3)
    check(FAKE.replies == [], "the accuracy demo consumed both scripted runs (no tool, then tool)")

    # Each tab asks with the model from its own .env key, and the model box changes only that tab.
    check(chat.model == settings.LLM_MODELS["chat"], f"tab 1 has its own model: {chat.model}")
    check(tools.model == settings.LLM_MODELS["tools"], f"tab 2 has its own model: {tools.model}")
    check(agent.model == settings.LLM_MODELS["agent"], f"tab 3 has its own model: {agent.model}")
    check(chat.payload()["model"] == settings.LLM_MODELS["chat"],
          f"tab 1's payload names its model: {chat.payload()['model']}")
    check(all(p.model_field is not None for p in PANELS.values()), "every tab has a model box in the left column")
    # Once the health check answers, the box lists what the endpoint serves, but the tab's own model
    # stays an option even when the endpoint does not list it.
    expected_models = sorted(set(["medium"] + list(settings.LLM_MODELS.values())))
    check(demo_ui.model_choices(tools, ["medium"]) == expected_models,
          f"the box lists the endpoint's models and keeps the tab's own: {demo_ui.model_choices(tools, ['medium'])}")

    chat.set_model("another-model")
    check(chat.payload()["model"] == "another-model",
          f"switching tab 1 changes only tab 1: {chat.payload()['model']}")
    check(tools.model == settings.LLM_MODELS["tools"] and agent.model == settings.LLM_MODELS["agent"],
          "the other tabs keep their own models")

    # The prompt follows the tool state: off means the prompt says nothing about tools.
    prompt_on = tools.system_prompt
    tools.set_tool(False)
    check("tool" not in tools.system_prompt.lower(),
          f"tool off, the prompt no longer mentions tools: {tools.system_prompt!r}")
    check("tools" not in tools.payload(), "tool off, the payload has no tool either")
    check(tools.prompt_field.value == tools.system_prompt, "the prompt box shows the tool-off version")
    tools.set_prompt("edited while the tool was off")
    tools.set_tool(True)
    check(tools.system_prompt == prompt_on, "toggling back restores the prompt you had while the tool was on")
    check(tools.prompt_text[False] == "edited while the tool was off", "the tool-off edit is kept separately")

    # Dark mode: the switch has to drive the dark mode element the page built, since that element is what
    # puts body--dark on the body and so redefines the CSS tokens. Writing to `ui.dark_mode` itself - the
    # class - changes nothing on the page, which is what the switch used to do.
    dark = sorted(user.find(ui.dark_mode).elements, key=lambda e: e.id)
    check(len(dark) == 1, f"the page builds one dark mode element: {len(dark)}")
    check(dark[0].value is False, "it starts light, the same as the switch")
    act(sorted(user.find(ui.switch).elements, key=lambda e: e.id)[0]).click()
    await asyncio.sleep(0.1)
    check(dark[0].value is True, f"flipping the switch turns dark mode on: {dark[0].value}")

    # Each launch point reads its own port, so app.py and the single-panel pages can run at the same
    # time, and each one names the panel it shows.
    check(settings.WEBUI_PORT == 3010, f"app.py keeps the port it had: {settings.WEBUI_PORT}")
    check(settings.WEBUI_PORT_CHAT == 3011, f"the chat launch point has its own: {settings.WEBUI_PORT_CHAT}")
    check(settings.WEBUI_PORT_TOOL == 3012, f"the tool launch point has its own: {settings.WEBUI_PORT_TOOL}")
    check(settings.WEBUI_PORT_AGENT == 3013, f"the agent launch point has its own: {settings.WEBUI_PORT_AGENT}")
    check(app_chat.PANEL_KEY == "chat", f"the chat launch point shows the chat panel: {app_chat.PANEL_KEY}")
    check(app_tool.PANEL_KEY == "tools", f"the tool launch point shows the tool panel: {app_tool.PANEL_KEY}")
    check(app_agent.PANEL_KEY == "agent", f"the agent launch point shows the agent panel: {app_agent.PANEL_KEY}")


async def main() -> None:
    demo_ui.make_panels = make_panels
    prepare_simulation()

    async with core.app.router.lifespan_context(core.app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(core.app), base_url="http://test") as http:
            user = User(http)
            await user.open("/")

            # Build app.py's page here rather than taking whatever "/" serves: importing a launch point
            # decorates a second "/" page, and the last one registered is the one the route answers with.
            with user.client:
                user.client.content.clear()
                app.index()

            await run_checks(user)

    print("\nall checks passed")


asyncio.run(main())
