"""Layout check: the split, the two panes, the draggable divider and the tab strip are all in the page.

The second half checks each single-panel launch point (app_chat.py, app_tool.py, app_agent.py) the same
way. Each page is built in the same simulated
client, one after the other, rather than fetched from "/": two `@ui.page("/")` decorators in one process
shadow each other (the last one registered is what the route serves), so building the page explicitly is
what makes each half see the page it is really about.
"""

import asyncio

import httpx2
from nicegui import core, ui
from nicegui.testing import User
from nicegui.testing.user_simulation import prepare_simulation

import app
import app_agent
import app_chat
import app_tool
import demo_ui
from llm import LLMClient

# The launch points to check, and what each one is expected to show: the panel it names, how many tool
# descriptions its column holds (0 means it says there is nothing to describe), and whether the accuracy
# demo belongs on it.
LAUNCH_POINTS = [
    (app_chat, "chat", 0, False),
    (app_tool, "tools", 1, True),
    (app_agent, "agent", 4, False),
]


def has(el, needle: str) -> bool:
    return needle in " ".join(list(el.classes))


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        raise SystemExit(1)


def child_names(element):
    return [type(k).__name__ for k in element.default_slot.children]


def count(elements, class_name: str) -> int:
    return len([e for e in elements if has(e, class_name)])


def check_three_tab_page(user: User) -> None:
    """app.py: the top box, the three-tab selector, and one split per tab."""
    elements = user.find(ui.element).elements
    panes = [e for e in elements if has(e, "pane-left")]
    divider = [e for e in elements if has(e, "divider")]
    splits = [e for e in elements if has(e, "split")]
    strips = [e for e in elements if has(e, "topbar")]
    tabs = [e for e in elements if type(e).__name__ == "Tab"]
    # Three tab buttons in the top strip, and three sub-tabs in each left column. A `ui.tab` is a
    # child of the `ui.tabs` it belongs to, so the bars are what the counts run on.
    top_bar = [k for k in strips[0].default_slot.children if type(k).__name__ == "Tabs"]
    left_bars = [e for e in elements if has(e, "left-tabs")]
    sub_tabs = sorted((e for e in tabs if has(e.parent_slot.parent, "left-tabs")), key=lambda e: e.id)

    check(len(splits) == 3, f"three splits, one per tab: {len(splits)}")
    check(len(panes) == 3, f"three payload panes: {len(panes)}")
    check(len(divider) == 3, f"three draggable dividers: {len(divider)}")
    check(len(strips) == 1, f"one light gray top: {len(strips)}")
    check(len(top_bar) == 1, f"the top holds its own tab bar: {len(top_bar)}")
    check(len(top_bar[0].default_slot.children) == 3,
          f"three tab buttons inside it: {len(top_bar[0].default_slot.children)}")
    check(len(left_bars) == 3, f"one sub-tab bar per left column: {len(left_bars)}")
    check(len(sub_tabs) == 9, f"three sub-tabs in each left column: {len(sub_tabs)}")
    check([t._props["name"] for t in sub_tabs] == ["config", "tools", "message"] * 3,
          f"the same three sub-tabs on all three tabs, in that order: {[t._props['name'] for t in sub_tabs]}")
    check("order: 2" in demo_ui.CSS.split(".left-tabs")[1][:120],
          "the sub-tab bar is the last thing in the column, so it reads along the bottom")
    check(bool(strips[0].default_slot.children), "the top holds the header row and the tab buttons")
    check(divider[0].tag == "div", f"the divider is a div with a mousedown handler: {divider[0].tag}")
    check(bool(divider[0]._event_listeners), "the divider has the drag event registered")

    # Right pane order: system prompt, then the conversation, then the input and buttons.
    right = [e for e in elements if has(e, "pane-right")]
    check(len(right) == 3, f"three right panes: {len(right)}")
    for i, pane in enumerate(right):
        kids = pane.default_slot.children
        names = [type(k).__name__ for k in kids]
        check(names[:3] == ["Card", "Column", "Column"],
              f"tab {i + 1} right pane is prompt card -> conversation -> input area: {names}")
        check(type(kids[0]).__name__ == "Card" and has(kids[0], "nicegui-card"),
              f"tab {i + 1} the system prompt is a card: {names}")
        check([type(k).__name__ for k in kids[0].default_slot.children] == ["Row", "Textarea"],
              f"tab {i + 1} the prompt card is shaped like a chat card: badge row, then the text")
        check(has(kids[1], "conversation"), f"tab {i + 1} second block is the conversation: {names}")
        bottom = kids[2]
        check(has(bottom, "bottom") and type(bottom).__name__ == "Column",
              f"tab {i + 1} last block is the input area: {names}")
        bottom_kids = [type(k).__name__ for k in bottom.default_slot.children]
        check(bottom_kids[0] == "Input", f"tab {i + 1} input comes before the buttons: {bottom_kids}")
        check("Row" in bottom_kids, f"tab {i + 1} buttons follow it: {bottom_kids}")
        check(len(bottom.default_slot.children) > 1, f"tab {i + 1} the buttons are there")

    # Each left column is the sub-tab bar plus the three panels it switches between.
    left_children = [child_names(p) for p in panes]
    check(all(c == ["Tabs", "TabPanels"] for c in left_children),
          f"the left column is the bar and the panels, nothing else: {left_children}")

    # The sub-panels inside the left columns. The main tab panel of tab 2 is also named `tools`,
    # so the class is what tells the two apart here.
    sub_panels = [e for e in elements if has(e, "sub-panel")]

    def sub(name: str):
        return sorted((p for p in sub_panels if p._props.get("name") == name), key=lambda e: e.id)

    # config: the payload, the model box, the tool switch and max_iterations.
    config = sub("config")
    check(len(config) == 3, f"a config sub-panel on each tab: {len(config)}")
    check([child_names(p) for p in config] == [["Label", "Label", "Code", "Select"],
                                        ["Label", "Label", "Code", "Select", "Checkbox", "Number"],
                                        ["Label", "Label", "Code", "Select", "Checkbox", "Number"]],
          f"config holds the payload first, then the model box, the tool switch and max_iterations: {[child_names(p) for p in config]}")
    check(all("model" in p.default_slot.children[2].content and
              "messages" in p.default_slot.children[2].content for p in config),
          "what config shows is the whole request body, not just the message list")

    # tools: the descriptions, one box per tool. Tab 1 has no tools, so it has nothing to edit.
    tool_panels = sub("tools")
    check(len(tool_panels) == 3, f"a tools sub-panel on each tab: {len(tool_panels)}")
    check(child_names(tool_panels[0]) == ["Label", "Label", "Label"],
          f"the chat tab says there is nothing to describe: {child_names(tool_panels[0])}")
    tool_lists = [p.default_slot.children[2] for p in tool_panels[1:]]
    check(all(has(t, "tool-list") for t in tool_lists),
          f"the descriptions keep a column of their own: {[child_names(t) for t in tool_lists]}")
    boxes = [[type(k).__name__ for k in t.default_slot.children] for t in tool_lists]
    check(boxes == [["Textarea"], ["Textarea", "Textarea", "Textarea", "Textarea"]],
          f"one description box per tool, in tab order: {boxes}")
    flat = [b for t in tool_lists for b in t.default_slot.children]
    check(all(has(b, "w-full") for b in flat),
          f"every description box spans the pane, so it follows the split: {len(flat)}")

    # message: the message array as JSON, then the diagram and the loop trace.
    message = sub("message")
    check(len(message) == 3, f"a message sub-panel on each tab: {len(message)}")
    check(all(child_names(p) == ["Label", "Code", "Label", "Code", "Column"] for p in message),
          f"the message sub-tab holds the JSON array, then the diagram and the trace: {[child_names(p) for p in message]}")
    check(all(has(p.default_slot.children[1], "code-block") and
              "role" in p.default_slot.children[1].content for p in message),
          "the JSON on that sub-tab is the message array on its own")
    traces = [p.default_slot.children[4] for p in message]
    check(all(has(t, "trace") for t in traces),
          f"the loop trace is in the message sub-tab on every tab: {len(traces)}")
    check(all(has(p.default_slot.children[3], "diagram") for p in message),
          "the loop diagram travels with the trace")


ROLE_FILL = {"system": "#5d8fb7", "user": "#9ec306", "assistant": "#ff8021", "tool": "#ebe600"}


def check_role_fills(user: User) -> None:
    """The role fills on app.py: which surfaces carry them, and which deliberately do not."""
    # Each role class carries its colour in one variable, so the shared `.fill` rule can read it.
    for role, color in ROLE_FILL.items():
        check(f".fill-{role} {{ --fill: {color}; }}" in demo_ui.CSS, f"the {role} fill is the colour you gave: {color}")
    check(".fill { background: var(--fill); color: var(--fill-ink); }" in demo_ui.CSS,
          "one rule paints every fill, with the fixed ink rather than the dark-mode text colour")
    check("--fill-ink: #000000" in demo_ui.CSS.split("body.body--dark")[0],
          "the ink is black, and defined outside the dark block so it stays black there in dark mode")
    black = ".fill, .fill *, .fill .code-block, .fill .code-block * { color: var(--fill-ink); }"
    check(black in demo_ui.CSS, "everything inside a filled card reads black: the text, the notes, the JSON")
    # `.muted` sets a colour on the same specificity, so whichever rule is later in the sheet wins - which
    # is what left the small notes on a card gray until the black rule moved below it.
    check(demo_ui.CSS.index(black) > demo_ui.CSS.index(".muted { color: var(--quiet); }"),
          "the black rule comes after `.muted`, so the notes on a card read black too")
    check(".fill .q-badge { background: color-mix(in srgb, var(--fill), #ffffff 30%) !important; color: var(--fill-ink) !important; font-size: 14px; font-weight: 700; }" in demo_ui.CSS,
          "the badge chip is the card colour a third lighter, black text 14px and bold - !important because "
          "Quasar's bg-<colour> helper classes are")
    # Checks the rules, not the comments: the comment above quotes `.q-badge { color: #fff }` as Quasar's
    # own rule, which is not one of ours.
    check(not any(line.startswith(".q-badge {") for line in demo_ui.CSS.split("\n")),
          "nothing outside a fill is touched, so the top bar badge and the trace chips stay at Quasar's 12px")
    # Scoped to the fills, which is what keeps the payload and the message array in the left column on their
    # own code colours.
    check("pane-left" not in black, "the black rule reaches nothing in the left column, so the JSON there keeps its colours")

    cards = [e for e in user.find(ui.element).elements if has(e, "nicegui-card")]
    prompt = [c for c in cards if has(c, "fill-system")]
    check(len(prompt) == 3, f"the three prompt cards carry the system fill: {len(prompt)}")
    inputs = [e for e in user.find(ui.element).elements if type(e).__name__ == "Input" and has(e, "fill-user")]
    check(len(inputs) == 3, f"the three message inputs carry the user fill: {len(inputs)}")
    check(len([c for c in cards if has(c, "fill")]) == 3,
          f"nothing else is filled before anything is sent: {len([c for c in cards if has(c, 'fill')])}")

    # The surfaces that stay plain: the tool description boxes (the fill you asked for was the message
    # cards), and the loop trace cards, which name an iteration rather than a role.
    check(not any(has(e, "fill") for e in user.find(ui.element).elements if has(e, "tool-desc")),
          "the tool description boxes keep the plain card background")
    # Nothing has been sent yet, so the only cards on the page are the three prompt cards.
    check(not any(has(c, "fill") for c in cards if has(c.parent_slot.parent, "trace")),
          "the loop trace cards keep the plain card background")


def check_launch_point(user: User, launcher, panel_key: str, tool_boxes: int, accuracy_demo: bool) -> None:
    """One launch point: a single panel on its own, no top box, no selector between the three tabs."""
    elements = user.find(ui.element).elements

    check(count(elements, "single") == 1,
          f"{launcher.__name__}: wrapped in .single, the class the taller split rule needs: {count(elements, 'single')}")
    check(count(elements, "topbar") == 0, f"{launcher.__name__}: no top box: {count(elements, 'topbar')}")
    check(count(elements, "split") == 1, f"{launcher.__name__}: one split, not one per tab: {count(elements, 'split')}")
    check(count(elements, "pane-left") == 1, f"{launcher.__name__}: one payload pane: {count(elements, 'pane-left')}")
    check(count(elements, "pane-right") == 1, f"{launcher.__name__}: one conversation pane: {count(elements, 'pane-right')}")
    check(count(elements, "divider") == 1, f"{launcher.__name__}: one draggable divider: {count(elements, 'divider')}")

    # With the selector gone, the only bar left is the sub-tab bar inside the left column.
    bars = [e for e in elements if type(e).__name__ == "Tabs"]
    check(len(bars) == 1 and has(bars[0], "left-tabs"),
          f"{launcher.__name__}: only the sub-tab bar is left: {[has(b, 'left-tabs') for b in bars]}")
    check([t._props["name"] for t in bars[0].default_slot.children] == ["config", "tools", "message"],
          f"{launcher.__name__}: still the same three sub-tabs, in order: {[t._props['name'] for t in bars[0].default_slot.children]}")

    # The panel it shows is the one this launch point names. The title line in build_panel is commented out,
    # so there is no markdown to read it from - the key the launcher sets is what names the panel, and the
    # first markdown on the page is now the wire block.
    check(launcher.PANEL_KEY == panel_key, f"{launcher.__name__} shows the {panel_key} panel: {launcher.PANEL_KEY}")
    config = [p for p in elements if has(p, "sub-panel") and p._props.get("name") == "config"]
    expected = ["Label", "Label", "Code", "Select"] + (["Checkbox", "Number"] if tool_boxes else [])
    check(len(config) == 1 and [type(k).__name__ for k in config[0].default_slot.children] == expected,
          f"{launcher.__name__} config sub-panel is {expected}: {[child_names(p) for p in config]}")

    tool_panels = [p for p in elements if has(p, "sub-panel") and p._props.get("name") == "tools"]
    if tool_boxes:
        check(child_names(tool_panels[0]) == ["Label", "Label", "Column"],
              f"{launcher.__name__} descriptions keep a column of their own: {child_names(tool_panels[0])}")
        boxes = [type(k).__name__ for k in tool_panels[0].default_slot.children[2].default_slot.children]
        check(boxes == ["Textarea"] * tool_boxes,
              f"{launcher.__name__} has {tool_boxes} description box(es): {boxes}")
    else:
        check(child_names(tool_panels[0]) == ["Label", "Label", "Label"],
              f"{launcher.__name__} says there is nothing to describe: {child_names(tool_panels[0])}")

    # The fills come from the same builder as app.py, so a launch point gets the same colours: the prompt
    # card is the system fill, and the message input is the user fill.
    cards = [e for e in elements if has(e, "nicegui-card")]
    bottom = [e for e in elements if has(e, "bottom")]
    check(len(cards) == 1 and has(cards[0], "fill-system"),
          f"{launcher.__name__} the prompt card carries the system fill: {sorted(cards[0].classes)}")
    check(len(bottom) == 1 and any(has(k, "fill-user") for k in bottom[0].default_slot.children),
          f"{launcher.__name__} its input carries the user fill: {[sorted(k.classes) for k in bottom[0].default_slot.children]}")

    has_demo = bool([e for e in elements if type(e).__name__ == "Button" and e.text == "Run the comparison"])
    check(has_demo == accuracy_demo, f"{launcher.__name__} accuracy demo: {has_demo} (expected {accuracy_demo})")

    # No switch left on these pages, so dark mode is simply off.
    dark = user.find(ui.dark_mode).elements
    check(len(dark) == 1 and list(dark)[0].value is False,
          f"{launcher.__name__} always light: {list(dark)[0].value if dark else None}")


async def main() -> None:
    prepare_simulation()

    async with core.app.router.lifespan_context(core.app):
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(core.app), base_url="http://test") as http:
            user = User(http)
            await user.open("/")

            with user.client:
                user.client.content.clear()
                app.index()
            check_three_tab_page(user)
            check_role_fills(user)

            # Each launch point in turn, built here rather than fetched from "/": two page decorators on
            # "/" in one process shadow each other, so the explicit build is what makes each check see the
            # page it is about. Clearing between them keeps the counts to one page at a time.
            for launcher, panel_key, tool_boxes, accuracy_demo in LAUNCH_POINTS:
                with user.client:
                    user.client.content.clear()
                    launcher.build_page_content(demo_ui.State(), LLMClient())
                check_launch_point(user, launcher, panel_key, tool_boxes, accuracy_demo)

    print("\nlayout checks passed")


asyncio.run(main())
