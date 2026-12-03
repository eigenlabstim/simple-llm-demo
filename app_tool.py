"""The tool calling page on its own, on its own port (3012).

Same panel as tab 2 of app.py - nothing taken away from it, including the side-by-side accuracy demo -
but with no top box and no selector between the three tabs. The panel, the layout and the handlers come
from demo_ui.py, so this file is only the page, the panel it shows and its port.

Run:  python app_tool.py
"""

from nicegui import ui

import demo_ui
import settings
from llm import LLMClient

# Which panel this launch point shows, and the port it runs on.
PANEL_KEY = "tools"


def build_page_content(state: demo_ui.State, client: LLMClient) -> None:
    """The page content, kept as a plain function so the checks can build it inside a client context.

    The decorated page below is only the wrapper: a page function cannot be called from a check without
    also registering a second "/" route that would shadow app.py's.
    """
    demo_ui.build_page(demo_ui.make_panels(state, client), PANEL_KEY)


@ui.page("/")
def index() -> None:
    build_page_content(demo_ui.State(), LLMClient())


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(host=settings.WEBUI_HOST, port=settings.WEBUI_PORT_TOOL,
           title="Tool calling - LLM loop demo", reload=settings.WEBUI_DEBUG,
           show=settings.WEBUI_OPEN_BROWSER)
