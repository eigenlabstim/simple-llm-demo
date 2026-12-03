"""The shared demo UI: the panels, the split layout, and the handlers behind the controls.

Every launch point builds from here - app.py (the three tabs, port 3010), app_chat.py (the chat loop
alone, 3011), app_tool.py (tool calling alone, 3012) and app_agent.py (the agent loop alone, 3013) -
so a change to a panel or to the layout shows up on all of them.

This module deliberately has no page and no ui.run. Each entry point registers its own page: two pages
on "/" in one process shadow each other, which is why the launch points cannot just import app.py.
"""

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from nicegui import ui

import loop
import settings
from llm import LLMClient
from math_text import render_math
from tools import CALCULATOR_AND_FILES, CALCULATOR_ONLY, TOOLS, build_tool_schema, execute
from transcript import Turn

ROLE_COLORS = {"system": "white", "user": "white", "assistant": "white", "tool": "white"}

DEFAULT_SYSTEM_PROMPT = "You are a concise assistant. Answer in at most two sentences."

TOOL_SYSTEM_PROMPT = (
    "You are an assistant with a calculator tool.\n"
    "Do every arithmetic calculation by calling the calculator tool. Never estimate a number from memory.\n"
    "After the tool returns its result, state the final answer in one sentence."
)

# What the prompt looks like when the tool is off: nothing in it says a tool exists, because the
# request being sent has no tool in it.
NO_TOOL_SYSTEM_PROMPT = (
    "You are an assistant that answers from what it already knows.\n"
    "Answer in one sentence."
)

AGENT_SYSTEM_PROMPT = (
    "You are an agent that works one step at a time.\n"
    "Break the request into steps, and use the tools that a step needs: the calculator for arithmetic, "
    "list_files to see what is in the workspace, read_file to read a file there, write_file to save one.\n"
    "Call one tool per step and use its result in the next step. Do not guess what a file contains - read it.\n"
    "Write the final answer only after every step is done."
)

EXAMPLES = {
    "chat": [
        "What is your name?",
    ],
    "tools": [
        "Multiply 602214076000000000000000 by 0.000000000000000000160217663 and give the exact result.",
    ],
    "agent": [
        "Find the job file in the workspace and follow it's instructions",
    ],
}

# A question the model can only get right by calling the tool: the product is exact, and no
# amount of recall produces these digits.
ACCURACY_QUESTION = "What is 1234567890123 * 9876543210987? Give the exact integer."

LOOP_DIAGRAM = """  you --> [ system prompt + full history ] --> model
   ^                                             |
   |                                             v
   |                                  tool call (the model asks)
   |                                             |
   +--------- history grows <---- tool result <--+
                     (loop until the model answers in text)
"""

# The three sub-tabs every left column gets, in the order they read along the bottom.
SUB_TABS = [("config", "config"), ("tools", "tools"), ("message", "message & trace")]

CSS = """
:root {
  --surface: #ffffff;
  --topbar: #d7dbe0;        /* light gray top */
  --tab: #f6f8fa;           /* the buttons themselves */
  --tab-active: #ffffff;
  --divider: #c2cad3;
  --hairline: #ccd3db;
  --quiet: #79818b;
  --alert: #b3261e;
  --card: #eaf2f8;           /* light blue, so the cards read as cards against the page */
  --fill-ink: #000000;       /* every fill carries black text, see the fill rules below */
  --mono: ui-monospace, 'Cascadia Mono', Consolas, monospace;
  --split-width: 400px;     /* the drag handle changes this one variable */
}
/* NiceGUI dark mode is a class on the body, so the tokens are redefined there. */
body.body--dark {
  --surface: #171a1f;
  --topbar: #3a4149;
  --tab: #454d56;
  --tab-active: #565f69;
  --divider: #5a636d;
  --hairline: #464e57;
  --quiet: #9aa4ae;
  --alert: #ff8a80;
  --card: #1d2631;
}

/* Top: light gray band, light buttons, each one outlined so the active tab reads clearly. */
.topbar { display: flex; flex-direction: column; gap: 8px; background: var(--topbar); padding: 10px; border-radius: 10px; }
.topbar .q-tab { background: var(--tab); border: 1px solid var(--hairline); border-radius: 8px; margin-right: 6px; }
.topbar .q-tab--active { background: var(--tab-active); box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18); } 
.topbar .q-tab__label { font-weight: 600; } 

/* Resizable split: payload on the left, conversation on the right. */
.split { display: flex; align-items: stretch; gap: 0; height: calc(100vh - 200px); min-height: 460px; }
.pane { display: flex; flex-direction: column; align-items: stretch; gap: 5px; padding: 5px; }
.pane-left { width: var(--split-width); min-width: 220px; max-width: 65vw; overflow: hidden; }
.pane-right { flex: 1; min-width: 240px; overflow: hidden; }
.divider { flex: 0 0 8px; cursor: col-resize; background: var(--divider); border-radius: 4px; }
.code-block { width: 100%; overflow: auto; }
.pane > .code-block { flex: 1 1 0; min-height: 140px; }
.diagram { flex: 0 0 auto; }
/* The left column is three sub-tabs, so the payload, the tool descriptions and the loop trace no
   longer share one column - on the agent tab there is not enough room for all three at once.
   The panels are built after the bar because they name it, so flex order is what puts the bar at
   the bottom of the column and gives the active panel the whole height. */
.left-tabs { order: 2; flex: 0 0 auto; align-self: stretch; background: var(--topbar); padding: 5px; border-radius: 8px; }
.left-tabs .q-tab { background: var(--tab); border: 1px solid var(--hairline); border-radius: 6px; padding: 4px 8px; font-size: 12px; font-weight: 600; }
.left-tabs .q-tab--active { background: var(--tab-active); box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18); }
.left-panels { order: 1; flex: 1 1 0; min-height: 0; }
.pane-left .sub-panel { display: flex; flex-direction: column; align-items: stretch; gap: 5px; padding: 0; height: 100%; overflow: auto; }
.pane-left .sub-panel > .code-block { flex: 1 1 0; min-height: 120px; }
.pane-left .sub-panel > .diagram { flex: 0 0 auto; min-height: 0; }
/* Tool descriptions: each box now has the sub-panel to itself, so only its height is capped. A
   NiceGUI column lines its children up at the left edge, so the explicit width is what makes them
   follow the split as it is dragged. */
.tool-list { flex: 1 1 0; min-height: 0; overflow: auto; }
.tool-desc { width: 100%; max-height: 110px; overflow: auto; }
.conversation, .trace { flex: 1 1 0; min-height: 120px; overflow: auto; }
.bottom { flex: 0 0 auto; align-self: stretch; }

/* Cards: 5px on every side - 5px inside, and 5px from the pane edge and from their neighbours. */
.q-card { background: var(--card); border: 1px solid var(--hairline); padding: 5px; }
.conversation, .trace { gap: 5px; }

/* Role fills: every card takes the colour of the role it holds, and the message input takes the user
   colour as well. The four colours are the same in dark mode, so the ink has to travel with them, and it
   is black on all four - about 15:1 on the yellow, 11:1 on the lime, 8.4:1 on the orange and 7.2:1 on the
   blue. These rules come after `.q-card` because that is what they have to override. */
.fill-system { --fill: #5d8fb7; }
.fill-user { --fill: #9ec306; }
.fill-assistant { --fill: #ff8021; }
.fill-tool { --fill: #ebe600; }
.fill { background: var(--fill); color: var(--fill-ink); }
/* Quasar paints a field from its inner control, so a filled field puts the colour there. The fields
   inside a filled card go transparent instead, so the card colour shows through rather than a white box. */
.fill .q-field__control { background: transparent; }
.fill-field .q-field__control { background: var(--fill); }
/* The chip on a filled card is the card's own colour, about a third lighter, so it still reads as a chip
   sitting on the card body, with the same black text - a size up from Quasar's 12px and bold, so the role
   reads as the card's label instead of a caption. Quasar gives a badge its colour as a `bg-<colour>` helper
   class, and those helper classes are `!important`, so the background and colour here have to be as well -
   the black text landed because `.q-badge { color: #fff }` is not, and the size and weight do not need it.
   A code block inside a card keeps its own panel background, so it still reads as a block against the fill
   - only its text changes. */
.fill .q-badge { background: color-mix(in srgb, var(--fill), #ffffff 30%) !important; color: var(--fill-ink) !important; font-size: 14px; font-weight: 700; }
/* The same 5px on the prompt field, the message box and the buttons, so the right column is consistent.
   Quasar fields are 56px tall by default, so let the height come from the content plus the padding. */
.pane-right .q-field__control { padding: 5px; height: auto; min-height: 24px; }
.pane-right .q-btn { padding: 5px; }

/* Left column: long payload lines wrap instead of running off to the right. */
.pane-left .code-block pre,
.pane-left .code-block pre code {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.pane-left .small, .pane-left .mono { overflow-wrap: anywhere; }

.mono { font-family: var(--mono); font-size: 13px; }
.small { font-size: 12px; }
.muted { color: var(--quiet); }
.error { color: var(--alert); }
/* Black for everything inside a filled card: the message text, the small notes on the card, and the JSON
   blocks inside it. This has to come after the rules above - `.muted` sets a colour on the same
   specificity, so whichever is later in the sheet wins, which is what left the notes gray. It is scoped to
   the fills, which is what keeps the payload and the message array in the left column on their own code
   colours - black on those blocks would take the one thing that makes them quick to read. */
.fill, .fill *, .fill .code-block, .fill .code-block * { color: var(--fill-ink); }
.turn-body { width: 100%; }
/* The rendered answer: tight margins inside the card, and long lines wrap instead of running off. */
.rendered { width: 100%; overflow-wrap: anywhere; }
.rendered p, .rendered ul, .rendered ol, .rendered pre, .rendered blockquote { margin: 0 0 4px; }
.rendered :first-child { margin-top: 0; }
.rendered pre { white-space: pre-wrap; overflow-wrap: anywhere; }
.rendered img { max-width: 100%; }
.step-line { font-family: var(--mono); font-size: 12px; word-break: break-word; }

/* A single-panel launch point has no top box, so the split takes the whole window instead of
   leaving room for one. Only pages built with the .single wrapper get this. */
.single .split { height: calc(100vh - 2rem); }

@media (max-width: 700px) {
  .split { flex-direction: column; height: auto; }
  .pane-left { width: 100%; max-width: none; }
  .divider { display: none; }
}
"""

# Drag the split. The width lives in one CSS variable, so all three tabs keep the same split.
DRAG_JS = """(e) => {
  if (!document.querySelector('.pane-left')) return;
  const root = document.documentElement;
  const startX = e.clientX;
  const startWidth = document.querySelector('.pane-left').getBoundingClientRect().width;
  const move = (ev) => {
    const limit = Math.min(window.innerWidth * 0.7, window.innerWidth - 320);
    const width = Math.max(220, Math.min(limit, startWidth + ev.clientX - startX));
    root.style.setProperty('--split-width', width + 'px');
  };
  const stop = () => {
    window.removeEventListener('mousemove', move);
    window.removeEventListener('mouseup', stop);
    document.body.style.userSelect = '';
  };
  document.body.style.userSelect = 'none';
  window.addEventListener('mousemove', move);
  window.addEventListener('mouseup', stop);
}"""


def fill_classes(role: str) -> str:
    """The classes a filled card or field gets: the shared fill rule plus that role's colour."""
    return f"fill fill-{role}"


def estimate_tokens(messages: List[Dict[str, Any]]) -> int:
    """Character/4 estimate, always shown as an estimate."""
    return len(json.dumps(messages)) // 4


@dataclass
class State:
    """Shared between tabs: the tool description edited on tab 2 is the one tab 3 sends."""

    # One description per tool, keyed by tool name, so the calculator description stays the same on
    # both tabs that use it.
    tool_descriptions: Dict[str, str] = field(
        default_factory=lambda: {tool.name: tool.description for tool in TOOLS.values()})


class Panel:
    """One tab: its own transcript, system prompt and wire view."""

    def __init__(self, key: str, title: str, blurb: str, prompt_with_tool: str, prompt_without_tool: str,
                 tool_enabled: bool, max_iterations: int, state: State, client: LLMClient,
                 tool_names: List[str] = None, reasoning_effort: Any = None) -> None:
        self.key = key
        self.title = title
        self.blurb = blurb
        # One prompt per tool state, so editing one does not overwrite the other.
        self.prompt_text: Dict[bool, str] = {True: prompt_with_tool, False: prompt_without_tool}
        self.tool_enabled = tool_enabled
        # Which tools this tab may ask for. The request only lists these, so a tool that is not in the
        # list is not a tool the model has.
        self.tool_names = list(tool_names or [])
        # The `reasoning_effort` field this panel puts in the request, if it puts one. None or empty means
        # the field is left out, which is what the other two panels do: the plain request is the side the
        # tool calling example gets compared against.
        self.reasoning_effort = reasoning_effort
        self.max_iterations = max_iterations
        self.state = state
        self.client = client
        # Each tab starts on its own model from the .env (LLM_MODEL_CHAT / LLM_MODEL_TOOL /
        # LLM_MODEL_AGENT), and can be switched from the model box in the left column.
        self.model = settings.LLM_MODELS.get(key, settings.LLM_MODEL)
        self.turns: List[Turn] = []
        self.busy = False

        self.transcript: Any = None
        self.wire: Any = None
        self.stats: Any = None
        self.error: Any = None
        self.trace: Any = None
        self.prompt_field: Any = None
        self.prompt_note: Any = None
        self.model_field: Any = None
        # The sub-tabs in the left column: config, tools, message. `message_code` is the message array
        # on its own, which is the part that grows turn by turn, and `tools_note` says whether the
        # descriptions on the tools tab are actually in the request.
        self.left_tabs: Any = None
        self.message_code: Any = None
        self.tools_note: Any = None

    # -- what would be sent right now -----------------------------------------

    @property
    def system_prompt(self) -> str:
        return self.prompt_text[self.tool_enabled]

    def set_prompt(self, value: str) -> None:
        self.prompt_text[self.tool_enabled] = value

    def set_tool(self, value: bool) -> None:
        """Turning the tool off also drops the tool from the prompt: the prompt should only say what is
        actually in the request."""
        self.tool_enabled = bool(value)
        if self.prompt_field is not None:
            self.prompt_field.value = self.system_prompt
        if self.prompt_note is not None:
            self.prompt_note.set_text(prompt_note(self))
        self.refresh_wire()

    def set_model(self, value: str) -> None:
        """The model for this tab only. Each tab keeps its own, so changing one does not move the others.

        The model box is what calls this, so there is no value to write back: assigning `.value` here
        would fire the change handler again and loop.
        """
        self.model = (value or "").strip() or settings.LLM_MODELS.get(self.key, settings.LLM_MODEL)
        self.refresh_wire()

    def messages(self) -> List[Dict[str, Any]]:
        return [{"role": "system", "content": self.system_prompt}] + [turn.as_message() for turn in self.turns]

    def tools(self) -> Optional[List[Dict[str, Any]]]:
        if not self.tool_enabled or not self.tool_names:
            return None
        return [build_tool_schema(name, self.state.tool_descriptions[name]) for name in self.tool_names]

    def payload(self) -> Dict[str, Any]:
        return self.client.build_payload(self.messages(), self.tools(), model=self.model,
                                         reasoning_effort=self.reasoning_effort)

    # -- rendering ------------------------------------------------------------

    def refresh_wire(self) -> None:
        if self.wire is None:
            return
        payload = self.payload()
        messages = payload["messages"]
        self.wire.content = json.dumps(payload, indent=2, default=str)
        if self.message_code is not None:
            # The message array on its own, without the model and temperature fields around it.
            self.message_code.content = json.dumps(messages, indent=2, default=str)
        if self.tools_note is not None:
            self.tools_note.set_text(tools_note(self))
        # Names the field when this panel sends one, so the effort is readable without opening the JSON.
        effort = "" if self.reasoning_effort in (None, "") else f" - reasoning_effort={self.reasoning_effort}"
        self.stats.set_text(
            f"POST {self.client.base_url}/chat/completions - model={self.model} - {len(messages)} messages - "
            f"~{estimate_tokens(messages)} tokens (estimate) - "
            f"{'tool included' if 'tools' in payload else 'no tool'}{effort}"
        )

    def render_transcript(self) -> None:
        if self.transcript is None:
            return
        self.transcript.clear()
        with self.transcript:
            for turn in self.turns:
                self.turn_card(turn)

    def turn_card(self, turn: Turn) -> None:
        # Filled with the colour of the role the card holds.
        with ui.card().classes(f"w-full gap-1 {fill_classes(turn.role)}"):
            with ui.row().classes("items-center no-wrap gap-2"):
                ui.badge(turn.role, color=ROLE_COLORS.get(turn.role, "grey"))
                if turn.name:
                    ui.label(f"tool_call_id={turn.tool_call_id}").classes("mono muted small")
                if turn.note:
                    ui.label(turn.note).classes("muted small")
                edited = ui.badge("edited", color="orange")
                edited.visible = turn.edited
                ui.checkbox("raw text", value=turn.role != "assistant",
                            on_change=lambda event: show_view(rendered, raw, bool(event.value))) \
                .classes("small")

            rendered = ui.markdown(render_math(turn.content or "(no text)")).classes("rendered")
            raw = ui.textarea(value=turn.content,
                              on_change=lambda event, t=turn, badge=edited, m=rendered:
                              self.mark_edited(t, event.value, badge, m)) \
            .props("autogrow").classes("turn-body mono")

            # The chatbot's answer shows as markdown. Every other message stays the text as typed,
            # and any card can be flipped to raw text so it is still editable.
            show_view(rendered, raw, turn.role != "assistant")

            if turn.tool_calls:
                ui.label("The model asked for this tool call; the tool's answer becomes the next message.").classes("small muted")
                ui.code(json.dumps(turn.tool_calls, indent=2, default=str), language="json").classes("code-block")

    def render_step(self, step: loop.Step) -> None:
        if self.trace is None:
            return
        with self.trace:
            with ui.card().classes("w-full gap-1"):
                with ui.row().classes("items-center no-wrap gap-2"):
                    ui.badge(f"iter {step.iteration}", color="primary")
                    ui.badge(step.kind, color="grey")
                ui.label(step.detail).classes("step-line")
                if step.payload:
                    ui.code(json.dumps(step.payload, indent=2, default=str), language="json").classes("code-block")

    def mark_edited(self, turn: Turn, value: str, badge, markdown=None) -> None:
        turn.content = value
        if not turn.edited:
            turn.edited = True
            badge.visible = True
        if markdown is not None:
            markdown.content = render_math(value) or "(no text)"
        self.refresh_wire()

    def clear(self) -> None:
        self.turns.clear()
        if self.trace is not None:
            self.trace.clear()
        self.render_transcript()
        self.refresh_wire()

    # -- the loop ---------------------------------------------------------------

    async def send(self, text: str) -> None:
        text = (text or "").strip()
        if not text or self.busy:
            return
        turn = Turn(role="user", content=text)
        self.turns.append(turn)
        with self.transcript:
            self.turn_card(turn)
        self.refresh_wire()
        await self.run_loop()

    async def run_loop(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.error.set_text("")
        try:
            outcome = await loop.run_loop(
                self.client, self.system_prompt, self.turns,
                tools=self.tools(), max_iterations=self.max_iterations, executor=execute,
                on_turn=self.show_turn, on_step=self.render_step, label=self.key, model=self.model,
                reasoning_effort=self.reasoning_effort)
            if not outcome["ok"]:
                self.error.set_text(outcome["error"])
            elif outcome["stopped"] == "max_iterations":
                self.error.set_text(f"Loop stopped at max_iterations={self.max_iterations} without a text answer.")
        finally:
            self.busy = False
            self.refresh_wire()

    def show_turn(self, turn: Turn) -> None:
        if self.transcript is None:
            return
        with self.transcript:
            self.turn_card(turn)
        self.refresh_wire()


# -----------------------------------------------------------------------------
# Building the tabs
# -----------------------------------------------------------------------------

def build_panel(panel: Panel, tool_controls: bool) -> None:
    # ui.markdown(f"**{panel.title}** - {panel.blurb}").classes("small")

    # A plain flex div instead of ui.row: ui.row lines its children up at the top, and these two
    # panes have to stretch to the same height.
    with ui.element("div").classes("split w-full"):
        # Left: the request, split into three sub-tabs with the bar along the bottom. One column cannot
        # hold the payload, four tool descriptions and the trace at once - on tab 3 that is what made it
        # unreadable. The tool definition is part of the request, so its controls stay on config; the
        # descriptions themselves get their own tab.
        with ui.column().classes("pane pane-left"):
            with ui.tabs().classes("left-tabs w-full") as panel.left_tabs:
                for name, label in SUB_TABS:
                    ui.tab(name, label)

            with ui.tab_panels(panel.left_tabs, value=SUB_TABS[0][0]).classes("left-panels w-full"):
                with ui.tab_panel("config").classes("sub-panel"):
                    ui.label("Request payload - the whole body as it would be sent now").classes("small muted")
                    panel.stats = ui.label("").classes("mono small muted")
                    panel.wire = ui.code("", language="json").classes("code-block")

                    # The model this tab calls, taken from its own .env key. Changing it here changes only
                    # this tab, and the `"model"` field in the payload above is the one that gets sent.
                    panel.model_field = ui.select(model_choices(panel), value=panel.model,
                                                  label="Model for this Tab",
                                                  on_change=lambda event: pick_model(panel, event.value)) \
                        .classes("w-full mono small")

                    if tool_controls:
                        ui.checkbox("Use this tool", value=panel.tool_enabled,
                                    on_change=lambda event: toggle_tool(panel, event.value)).classes("small")
                        ui.number("max_iterations", value=panel.max_iterations, min=1, max=20,
                                  on_change=lambda event: set_max_iterations(panel, event.value)).classes("small")

                with ui.tab_panel("tools").classes("sub-panel"):
                    # One description per tool, editable: the schema is the only thing the model knows about
                    # a tool, so changing the wording for read_file changes how the model uses it.
                    ui.label("Tool descriptions - the only thing the model knows about each tool").classes("small muted")
                    panel.tools_note = ui.label("").classes("mono small muted")
                    if panel.tool_names:
                        with ui.column().classes("tool-list w-full gap-2"):
                            for name in panel.tool_names:
                                ui.textarea(value=panel.state.tool_descriptions[name],
                                            on_change=lambda event, tool=name: set_tool_description(panel, tool, event.value),
                                            label=name).props("autogrow").classes("w-full mono tool-desc")
                    else:
                        ui.label("This tab has no tools, so there is nothing here to describe.").classes("small muted")

                with ui.tab_panel("message").classes("sub-panel"):
                    ui.label("The message array as JSON - system first, then the transcript as it now stands").classes("small muted")
                    panel.message_code = ui.code("", language="json").classes("code-block")
                    ui.label("Loop trace - one card per iteration").classes("small muted")
                    ui.code(LOOP_DIAGRAM, language="text").classes("code-block diagram")
                    panel.trace = ui.column().classes("trace w-full gap-2")

        ui.element("div").classes("divider").props('title="drag to resize"').on("mousedown", js_handler=DRAG_JS)

        # Right: the system prompt as the first card - it is the first message in the array - then
        # the conversation, then the input and the buttons.
        with ui.column().classes("pane pane-right"):
            # The system prompt is the first card, so it takes the system fill.
            with ui.card().classes(f"w-full gap-1 {fill_classes('system')}"):
                with ui.row().classes("items-center no-wrap gap-2"):
                    ui.badge("system", color=ROLE_COLORS["system"])
                    panel.prompt_note = ui.label(prompt_note(panel)).classes("muted small")
                panel.prompt_field = ui.textarea(value=panel.system_prompt,
                                                 on_change=lambda event: set_system_prompt(panel, event.value)) \
                    .props("autogrow").classes("turn-body mono")

            panel.transcript = ui.column().classes("conversation w-full gap-2")
            panel.render_transcript()

            with ui.column().classes("bottom w-full gap-2"):
                # What you type is user text, so the input takes the user fill. `fill-field` is the variant
                # that paints Quasar's own control, since a field is coloured from inside, not from the
                # element itself.
                field = ui.input(placeholder="Type a message").classes(f"w-full mono {fill_classes('user')} fill-field")

                async def on_keydown(event, panel=panel, field=field) -> None:
                    args = event.args
                    key = args.get("key") if isinstance(args, dict) else getattr(args, "key", None)
                    if key == "Enter":
                        await panel.send(field.value)

                field.on("keydown", on_keydown)

                with ui.row().classes("gap-2 items-center no-wrap w-full"):
                    ui.button("Send", on_click=lambda: panel.send(field.value))
                    ui.button("Re-run the loop", color="grey", on_click=lambda: panel.run_loop()).props("flat")
                    ui.button("Clear", color="grey", on_click=lambda: panel.clear()).props("flat")

                with ui.row().classes("gap-2 items-center no-wrap w-full"):
                    for example in EXAMPLES[panel.key]:
                        ui.button(example, on_click=lambda e, ex=example, f=field: fill(f, ex)).props("flat size=sm")

                panel.error = ui.label("").classes("error mono small")

            panel.refresh_wire()


def show_view(rendered, raw, raw_visible: bool) -> None:
    """Show the rendered markdown or the raw text of a card."""
    if rendered is not None:
        rendered.visible = not raw_visible
    if raw is not None:
        raw.visible = raw_visible


def prompt_note(panel: Panel) -> str:
    """What the prompt card says about the current tool state."""
    return " " #"the first message of the array; " + ("it tells the model it has the tool" if panel.tool_enabled else "it says nothing about tools")


def tools_note(panel: Panel) -> str:
    """What the tools sub-tab says about the current tool state.

    A description only reaches the model when the tool is in the request, so the tab has to say whether
    the text you are editing is being sent.
    """
    if not panel.tool_names:
        return "this tab has no tools, so nothing here is sent"
    if panel.tool_enabled:
        return f"the tool is on - these {len(panel.tool_names)} descriptions are in the request"
    return "the tool is off, so none of these descriptions is in the request"


def fill(field, text: str) -> None:
    field.value = text


def set_system_prompt(panel: Panel, value: str) -> None:
    panel.set_prompt(value)
    panel.refresh_wire()


def set_tool_description(panel: Panel, name: str, value: str) -> None:
    """A description is shared by every tab that lists that tool, so tab 2 and tab 3 stay in step."""
    panel.state.tool_descriptions[name] = value
    panel.refresh_wire()


def toggle_tool(panel: Panel, value: bool) -> None:
    panel.set_tool(value)


def set_max_iterations(panel: Panel, value: Any) -> None:
    try:
        panel.max_iterations = int(value)
    except (TypeError, ValueError):
        pass


def pick_model(panel: Panel, value: Any) -> None:
    panel.set_model(str(value or ""))


def model_choices(panel: Panel, extra: List[str] = None) -> List[str]:
    """The configured models, plus any the endpoint reports, so the tab's own is always an option.

    Several tabs can name the same model, so this is a set: two tabs both on `stable` is one choice.
    """
    names = {panel.model} | set(settings.LLM_MODELS.values()) | set(extra or [])
    return sorted(n for n in names if n)


def model_summary() -> str:
    """The per-tab models as they are configured, in tab order."""
    return ", ".join(f"{key}={settings.LLM_MODELS[key]}" for key in ("chat", "tools", "agent"))


def set_dark(dark_mode: Any, event) -> None:
    """Turn this client's dark mode on or off.

    Dark mode is an element, not a global: `ui.dark_mode` is the class, so assigning `.value` on it
    writes a class attribute and nothing is ever sent to the browser - the switch flipped and the page
    stayed light. Setting the value on the element built for this client sends the update, and NiceGUI
    then puts `body--dark` on the body, which is where the tokens above are redefined.
    """
    dark_mode.value = event.value


def build_accuracy_demo(panel: Panel) -> None:
    """The same question asked twice against a clean transcript: with the tool and without it."""
    ui.markdown("**Side-by-side accuracy demo** - one question, two runs against a clean transcript "
                "(system prompt + the question only). Each run gets the prompt for its own tool state, so "
                "neither is told about a tool it cannot call, and the difference on screen is the tool. "
                "Both runs use the model this tab is set to (the model box above).").classes("small")

    question = ui.input(value=ACCURACY_QUESTION, placeholder="question").classes("w-full mono")

    with ui.row().classes("w-full gap-3"):
        left = ui.column().classes("flex-1 min-w-0 gap-1")
        right = ui.column().classes("flex-1 min-w-0 gap-1")

    async def compare() -> None:
        text = (question.value or "").strip()
        if not text or panel.busy:
            return

        no_tool_prompt = panel.prompt_text[False]
        with_tool_prompt = panel.prompt_text[True]

        with left:
            ui.markdown("**Without the calculator** - the prompt says nothing about tools")
            ui.label(f"model: {panel.model}").classes("mono small muted")
            ui.spinner()
        with right:
            ui.markdown("**With the calculator** - the prompt names the tool")
            ui.label(f"model: {panel.model}").classes("mono small muted")
            ui.spinner()

        # Both runs of the comparison carry the panel's reasoning_effort, so the only difference between the
        # two sides on screen stays the tool.
        plain = await loop.run_loop(panel.client, no_tool_prompt, [Turn(role="user", content=text)],
                                    tools=None, max_iterations=1, executor=execute,
                                    label="accuracy - no tool", model=panel.model,
                                    reasoning_effort=panel.reasoning_effort)
        tool = await loop.run_loop(panel.client, with_tool_prompt, [Turn(role="user", content=text)],
                                   tools=[build_tool_schema(name, panel.state.tool_descriptions[name])
                                          for name in panel.tool_names],
                                   max_iterations=panel.max_iterations, executor=execute,
                                   label="accuracy - tool", model=panel.model,
                                   reasoning_effort=panel.reasoning_effort)

        left.clear()
        right.clear()
        with left:
            ui.markdown("**Without the calculator** - the prompt says nothing about tools")
            ui.label(f"model: {panel.model}").classes("mono small muted")
            ui.code(no_tool_prompt, language="text").classes("code-block")
            if not plain["ok"]:
                ui.label(plain["error"]).classes("mono small error")
            else:
                ui.markdown(render_math(plain["steps"][-1].detail)).classes("rendered")
        with right:
            ui.markdown("**With the calculator** - the prompt names the tool")
            ui.label(f"model: {panel.model}").classes("mono small muted")
            ui.code(with_tool_prompt, language="text").classes("code-block")
            if not tool["ok"]:
                ui.label(tool["error"]).classes("mono small error")
                return
            for step in tool["steps"]:
                if step.kind == "tool":
                    ui.label(step.detail).classes("step-line")
            ui.markdown(render_math(tool["steps"][-1].detail)).classes("rendered")

    ui.button("Run the comparison", on_click=compare).props("flat")


def make_panels(state: State, client: LLMClient) -> Dict[str, Panel]:
    return {
        "chat": Panel("chat", "Chat loop", " ",
                      DEFAULT_SYSTEM_PROMPT, DEFAULT_SYSTEM_PROMPT, False, 1, state, client),
        # Only this panel sends a reasoning_effort, so the other two stay the plain request to compare
        # against. The value comes from the .env; empty leaves the field out.
        "tools": Panel("tools", "Tool calling", " ",
                       TOOL_SYSTEM_PROMPT, NO_TOOL_SYSTEM_PROMPT, True, 4, state, client,
                       tool_names=CALCULATOR_ONLY, reasoning_effort=settings.LLM_REASONING_EFFORT),
        "agent": Panel("agent", "Agent loop", " ",
                       AGENT_SYSTEM_PROMPT, NO_TOOL_SYSTEM_PROMPT, True, settings.MAX_AGENT_ITERATIONS,
                       state, client, tool_names=CALCULATOR_AND_FILES),
    }


# What each launch point shows: the chat loop has no tool to toggle, and only the tool calling page
# carries the side-by-side accuracy demo.
TOOL_CONTROLS = {"chat": False, "tools": True, "agent": True}
ACCURACY_DEMO = {"tools"}


def build_page(panels: Dict[str, Panel], key: str) -> None:
    """A launch point with one panel: no title box, no selector between the three tabs.

    Kept as a function rather than a decorated page so the checks can build it inside a client context
    without a second "/" route. The entry point scripts decorate their own page and call this.
    """
    ui.add_css(CSS)
    # Always light on these pages: with the top box gone there is no dark switch left, so dark mode is
    # turned off here instead of following the run config or the system.
    ui.dark_mode(False)

    with ui.element("div").classes("single w-full gap-2"):
        build_panel(panels[key], tool_controls=TOOL_CONTROLS[key])
        if key in ACCURACY_DEMO:
            build_accuracy_demo(panels[key])
