"""Three-tab teaching demo for how a chat app talks to an LLM.

Tab 1 - Chat loop     every message is editable; the whole transcript is re-sent on every turn
Tab 2 - Tool calling  one calculator tool, on/off toggle, editable tool description, accuracy demo
Tab 3 - Agent loop    request -> tool call -> tool result -> request again, shown iteration by iteration;
                      the calculator plus list_files / read_file / write_file, which see agent_workspace only

Layout: the request payload in a resizable left column, the conversation in the right one
(system prompt, then the messages, then the input and buttons).

The panels, the layout and the handlers live in demo_ui.py, which the single-panel launch points
(app_chat.py, app_tool.py, app_agent.py) build from as well. This file only holds the top box, the
three-tab selector and its own port.

Run:  python app.py
"""

from nicegui import ui

import demo_ui
import settings
from llm import LLMClient


@ui.page("/")
def index() -> None:
    state = demo_ui.State()
    client = LLMClient()
    panels = demo_ui.make_panels(state, client)

    ui.add_css(demo_ui.CSS)

    with ui.element("div").classes("topbar w-full"):
        with ui.row().classes("w-full items-center gap-3 no-wrap"):
            ui.label("LLM loop demo").classes("text-lg")
            ui.label(f"{client.base_url} - models: {demo_ui.model_summary()}").classes("mono small muted")
            status = ui.badge("checking", color="grey")
            # Built here, in the page function, so it belongs to this client: one browser in dark mode
            # does not make the others dark. Starts light so the switch reads the same as the page.
            dark_mode = ui.dark_mode(False)
            ui.switch("dark", on_change=lambda event: demo_ui.set_dark(dark_mode, event)).props("size=sm")

        with ui.tabs().classes("w-full") as tabs:
            ui.tab("chat", label="1 - Chat loop")
            ui.tab("tools", label="2 - Tool calling")
            ui.tab("agent", label="3 - Agent loop")

    async def check() -> None:
        models = await client.check()
        if models is None:
            status.color = "red"
            status.set_text("endpoint unreachable")
            return

        status.color = "green"
        status.set_text(f"reachable ({len(models)} model(s))")

        # Fill each tab's model box with what the endpoint actually serves, keeping the tab's own
        # configured model as the current choice.
        for panel in panels.values():
            if panel.model_field is not None:
                panel.model_field.options = demo_ui.model_choices(panel, models)
                panel.model_field.update()

        unserved = sorted(m for m in settings.LLM_MODELS.values() if m and m not in models)
        if unserved:
            status.color = "orange"
            status.set_text(f"reachable, but not served: {', '.join(unserved)}")

    ui.timer(0.2, check, once=True)

    with ui.tab_panels(tabs, value="chat").classes("w-full gap-3"):
        with ui.tab_panel("chat"):
            demo_ui.build_panel(panels["chat"], tool_controls=False)
        with ui.tab_panel("tools"):
            demo_ui.build_panel(panels["tools"], tool_controls=True)
            demo_ui.build_accuracy_demo(panels["tools"])
        with ui.tab_panel("agent"):
            demo_ui.build_panel(panels["agent"], tool_controls=True)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(host=settings.WEBUI_HOST, port=settings.WEBUI_PORT,
           title="LLM loop demo", reload=settings.WEBUI_DEBUG,
           show=settings.WEBUI_OPEN_BROWSER)
