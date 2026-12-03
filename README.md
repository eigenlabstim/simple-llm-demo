# LLM loop demo

A local three-tab web app for explaining how a chat app talks to a model: the system prompt,
the chat loop, tool calls, and the agent loop. Every message in the transcript is editable, and
the exact request payload is shown beside it, so you can watch a change made three turns ago
show up in the next request.

## Layout

Every tab is the same two columns:

- **Left** - three sub-tabs, with the bar along the bottom, because one column cannot hold all of it at
  once (on tab 3 it could not):
  - **config** - the request payload as it would be sent right now, rebuilt from the possibly edited
    transcript, then the model this tab calls, the `Use this tool` checkbox and `max_iterations`.
  - **tools** - the editable tool descriptions, one box per tool. The checkbox that decides whether a
    description is sent stays on config, so this tab says whether what you are editing is in the request.
    Tab 1 has no tools, so it says so.
  - **message & trace** - the message array as JSON on its own, then the loop trace: one card per
    iteration. Every tab has one, including tab 1, where a send is a single iteration.

  The sub-tab is only a view: the payload, the JSON and the trace are all rebuilt from the transcript
  no matter which one you are looking at.
- **Right** - the system prompt at the top, as a card with a `system` badge like any other message
  (it is the first message of the array), then the conversation, then the input and the buttons.

Drag the bar between them to resize; the width is shared by all three tabs. The tab buttons sit
on a light gray strip at the top, each one outlined so the active tab reads clearly. Cards are a
light blue panel with a hairline edge, with 5px on every side - inside, between cards, and from the
column edge in both columns; the message box and the buttons use the same 5px. Payload lines wrap
instead of scrolling sideways. Below 700px the two columns stack.

## Run

```powershell
python -m venv .venv
.venv\Scripts\activate            # Activate venv (windows)
pip install -r requirements.txt   # Install requirements
python app.py                     # opens http://127.0.0.1:3010
```

On cmd.exe use `.venv\Scripts\activate`, and on bash or zsh use `source .venv/bin/activate`. The
checks in `test_*.py` need the same environment, so run them with the venv active as well.

`app.py` launches the tabbed version with all 3 demos available via tabs.  Single page versions are launchable with `app_chat.py`, `app_tool.py`, `app_agent.py`.  Each single page version launches on a separate port so they can run simultaneously.

## Configuration

Everything comes from the `.env` file in this folder: copy `.env.example`, fill in your own
endpoint, model and key. A real environment variable still overrides the file.

| Key | What it does |
| --- | --- |
| `LLM_BASE_URL` | OpenAI-compatible server, called at `/chat/completions` |
| `LLM_MODEL_CHAT`, `LLM_MODEL_TOOL`, `LLM_MODEL_AGENT` | model for tab 1, tab 2 and tab 3 |
| `LLM_MODEL` | fallback for any tab whose own key is not set |
| `LLM_API_KEY` | bearer token; no key means no `Authorization` header |
| `LLM_TEMPERATURE` | 0.2 by default, so runs repeat - the point is what the history changes |
| `LLM_REQUEST_TIMEOUT` | seconds per request, including the time the server spends generating the answer. The connection itself has its own 10s, so a dead endpoint fails fast while a long generation keeps the full allowance |
| `MAX_AGENT_ITERATIONS` | starting value of the loop cap on tab 3 |
| `AGENT_WORKSPACE` | the only folder the file tools can touch; defaults to `agent_workspace` in this project |
| `WEBUI_HOST`, `WEBUI_PORT`, `WEBUI_DEBUG`, `WEBUI_OPEN_BROWSER` | server |
| `DEBUG` | terminal output: `[REQUEST]`, `[RESPONSE]`, `[TOOL]` |

## Models per tab

Each tab calls its own model, read from the `.env`, so the same prompt can go to a small model on tab 1
and a bigger one on tabs 2 and 3. The model box in the left column changes only that tab - the other two
keep what they were configured with - and the `"model"` field in the payload is the one that gets sent.
The loop trace names the model on each answer, so you can see which model replied on which iteration.

Switching the model changes what the *next* request would send, exactly like editing a past message:
nothing is re-run until you press Re-run the loop. The accuracy demo uses tab 2's model for both sides,
so the difference between the two columns stays the tool.

The header lists all three configured models, and the health check warns when one of them is not served
by the endpoint (it fills each model box with what the endpoint does report, keeping the tab's own).

## Tab 1 - Chat loop

Each card holds both views of a message. The chatbot's answer renders as markdown - headings, lists,
code blocks - and the **raw text** checkbox on the card flips it back to the textarea so it can
still be edited; your own messages and the tool results start as raw text. Edit one, press **Re-run
the loop**, and the answer changes, because the request is rebuilt from the transcript as it now
stands rather than from what the model originally said - and editing the raw text redraws the
rendered card as well. The left column is the payload that will be sent: the system message, every
message in order, the message count and an approximate token count - and the `edited` badge on a
card tells you which message in that array was changed by hand.

The model writes math in LaTeX (`$6.02214076 \times 10^{23}$`), which markdown shows as literal
text. `math_text.py` converts the form models actually use into text the browser can display -
symbols, unicode superscripts, and `<sup>`/`<sub>` when unicode has nothing for it - so `× 10²³`
reads properly with no math library and no internet.

Math or money is decided by the shape of the span, not by whether it has a LaTeX command: a span that
runs over words (`$5 and $6 today`) is prose and stays as written, while one clean token
(`$96457.01460059999$`, a calculator answer) or an expression with spaces (`$2 + 3$`) is read as math
and the dollar signs are dropped as delimiters.

## Tab 2 - Tool calling

One tool: `calculator`. A checkbox turns tool usage on and off, and the tool description is
editable - that description plus the parameter schema is the only thing the model knows about
the tool. The evaluator is a whitelisted AST walk (no `eval`), so `2**256` is exact and integer
results stay exact.

Unchecking the box also swaps the system prompt to a version that says nothing about tools, so the
prompt only claims what the request can actually do. Each side keeps its own text: editing the
prompt while the tool is off does not overwrite the version you had while it was on, and the prompt
card shows which one is active.

The **side-by-side accuracy demo** asks the same question twice against a clean transcript -
once with no tool and the tool-free prompt, once with the tool and the prompt that names it - so
the difference on screen is the tool and the prompt that matches it.

## Tab 3 - Agent loop

The loop, drawn out: request, tool call, tool result, request again, until the model answers in
text or the iteration cap is hit. Each iteration shows the message array it sent, so you can see
the history growing turn by turn, and the cap is a number you can change and trip on purpose.
The step cards are in the left column, under the payload: the request on the left is what goes
out, the trace below it is what came back.

Tab 3 has four tools: the calculator plus `list_files`, `read_file` and `write_file`. The three file
tools see one folder only - `agent_workspace`. Every name the model writes is resolved against that
folder and refused if it lands outside it, including `..`, an absolute path, and a symlink inside the
workspace that points out of it. Reads are capped at 10000 characters and writes at 30000, and a cut read
says how much was cut. The cap is stated in the tool description as well, from the same constant, so the
model is told the number the code actually enforces.

A refusal is returned as an `Error: ...` tool result rather than a crash, so the model reads its own
mistake in the transcript and changes course - the other half of an agent loop. Tab 2 keeps the single
calculator tool, so the accuracy demo there still compares one tool against none.

## Things worth showing in a walkthrough

- Edit an assistant message, re-run, and the answer follows the edit instead of the original.
- Edit a *tool result* to something wrong, re-run, and the model reasons from your wrong number.
- Toggle the tool off and ask the same arithmetic question; compare with the accuracy demo.
- Rewrite the tool description so it says "only handle integers", then ask for a decimal - the
  model stops calling the tool, or calls it differently.
- Drop `max_iterations` to 2 and ask for a three-step calculation: the guard trips.
- Ask the agent to read `../something`, and watch the refusal land in the transcript as a tool result
  that the model then reasons from.
- Rewrite the `read_file` description so it says "read only the first line", then ask what a file says -
  the model follows the description you wrote, not the code.

## Files

| File | Contents |
| --- | --- |
| `app.py` | NiceGUI page, three tabs, editable transcript, wire view |
| `loop.py` | the agent loop, kept apart from the UI so it can be read and tested alone |
| `transcript.py` | `Turn` - one message, and the message dict it becomes on the next request |
| `llm.py` | aiohttp client for one OpenAI-compatible endpoint |
| `calculator.py` | the safe evaluator |
| `math_text.py` | LaTeX math the model writes -> text the browser can show, without a math library |
| `tools.py` | the tool registry: names, descriptions, parameter schemas, and the dispatch by name |
| `file_tools.py` | list / read / write, restricted to the agent workspace |
| `settings.py` | reads `.env` |
| `layout_check.py` | the two-column layout, checked from the element tree |

## Tests

All five run without a model and without a browser, as plain scripts (no pytest).

```powershell
python test_loop.py         # loop bookkeeping: transcript growth, tool results, the iteration cap, the tool name
python test_ui.py           # UI wiring through NiceGUI's testing client: inputs, buttons, rendering, per-tab model
python test_math_text.py    # the math converter: exponents, fractions, symbols, dollar amounts
python test_file_tools.py   # the file tools: write, read, list, and the workspace boundary
python layout_check.py      # the split: the three sub-tabs in each left column, draggable divider, right pane order per tab
```

They check the app's own bookkeeping and structure, not what a model happened to say. The drag
itself is client-side JavaScript, so it only shows up in a real browser. `test_file_tools.py` points the
tools at a temporary folder, so it never writes in `agent_workspace`.

## License

Apache License 2.0 - see `LICENSE`. Copyright 2026 Eigenlabs LLC. Redistribution has to carry
the license and the `NOTICE` file, and keep the attribution notices in the source; `NOTICE` also
asks for credit in documentation or the interface for substantial reuse.
