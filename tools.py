"""The tools the demo exposes, and the schema that describes each one to the model.

The descriptions are editable in the UI, which is the point: the schema is the only thing the model
knows about a tool, so changing the wording changes how the model uses it. Each tool here is a name,
a description, the parameters it accepts, and the function that actually runs.

Run:  python test_tools.py
"""

import json
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import calculator
import file_tools

CALCULATOR_DESCRIPTION = (
    "Evaluate a mathematical expression and return the exact numeric result. "
    "Use this tool for every arithmetic calculation, especially expressions involving very "
    "large or very small numbers written in scientific notation, such as 6.022e23 * 1.602e-19. "
    "Never carry out a calculation from memory or by mental estimation - call this tool instead. "
    "The expression may use + - * / // % ** and parentheses, and the functions "
    "abs, round, floor, ceil, sqrt, exp, log, log2, log10, sin, cos, tan. "
    "The constants pi and e are available. Write exponentiation as **, not ^. "
    "Results are returned as plain text in scientific notation when the magnitude is "
    "outside the range 1e-4 to 1e6."
)

LIST_FILES_DESCRIPTION = (
    "List what is in the agent workspace, one line per entry with its size in bytes. "
    "Call it before reading or writing anything: it is the only way to find out what is there, "
    "so never guess a file name from memory. "
    "It reads one folder at a time; leave subdirectory empty for the top of the workspace. "
    "Only the agent workspace is visible - a path outside it is refused."
)

READ_FILE_DESCRIPTION = (
    "Read a text file in the agent workspace and return its contents as text. "
    "Use it whenever a file is the source of an answer - read the file rather than remembering it. "
    "Pass the name exactly as list_files reports it, relative to the workspace, such as \"notes.txt\". "
    f"A file longer than {file_tools.MAX_READ_CHARS} characters is cut, and the result says how much was cut. "
    "Only the agent workspace is visible - a path outside it is refused."
)

WRITE_FILE_DESCRIPTION = (
    "Write a text file in the agent workspace, creating it or replacing what is there, and report what "
    "happened. Pass the name relative to the workspace and the whole contents in one call - write a file "
    f"in one call, not several small ones, and keep the contents under {file_tools.MAX_WRITE_CHARS} "
    "characters. Do not overwrite a file you have not read unless the task asks for it. The result is a "
    "confirmation, not the contents, so the final answer does not need to repeat the text back. "
    "Only the agent workspace can be written to."
)

CALCULATOR_PARAMS = {
    "type": "object",
    "properties": {
        "expression": {
            "type": "string",
            "description": (
                'The mathematical expression to evaluate, for example "6.022e23 * 1.602e-19". '
                "Use ** for exponentiation."
            ),
        }
    },
    "required": ["expression"],
}

LIST_FILES_PARAMS = {
    "type": "object",
    "properties": {
        "subdirectory": {
            "type": "string",
            "description": "A folder inside the agent workspace, relative to it. Leave it empty for the top of the workspace.",
        }
    },
    "required": [],
}

FILE_PARAMS = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": 'The file inside the agent workspace, named relative to it, for example "notes.txt".',
        }
    },
    "required": ["name"],
}

WRITE_PARAMS = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": 'The file inside the agent workspace, named relative to it, for example "notes.txt".',
        },
        "contents": {
            "type": "string",
            "description": "The full text to write. The file is created, or replaced if it already exists.",
        }
    },
    "required": ["name", "contents"],
}


@dataclass(frozen=True)
class Tool:
    """One tool as the model sees it, plus the function that runs it."""

    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[..., str]


def run_calculator(expression: str = "") -> str:
    return calculator.evaluate(str(expression or ""))


CALCULATOR_TOOL = Tool("calculator", CALCULATOR_DESCRIPTION, CALCULATOR_PARAMS, run_calculator)
LIST_FILES_TOOL = Tool("list_files", LIST_FILES_DESCRIPTION, LIST_FILES_PARAMS, file_tools.list_files)
READ_FILE_TOOL = Tool("read_file", READ_FILE_DESCRIPTION, FILE_PARAMS, file_tools.read_file)
WRITE_FILE_TOOL = Tool("write_file", WRITE_FILE_DESCRIPTION, WRITE_PARAMS, file_tools.write_file)

TOOLSET = [CALCULATOR_TOOL, LIST_FILES_TOOL, READ_FILE_TOOL, WRITE_FILE_TOOL]
TOOLS = {tool.name: tool for tool in TOOLSET}

# Which tools each tab is allowed to ask for. Tab 2 stays the single-tool tab so the accuracy demo
# compares one tool against none; tab 3 gets the file tools as well.
CALCULATOR_ONLY = ["calculator"]
FILE_ONLY = ["list_files", "read_file", "write_file"]
CALCULATOR_AND_FILES = CALCULATOR_ONLY + FILE_ONLY


def build_tool_schema(name: str, description: str = None) -> Dict[str, Any]:
    """The tool definition as it appears in the request payload."""
    tool = TOOLS.get(name)
    if tool is None:
        raise KeyError(f"unknown tool {name!r}")
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": description if description is not None else tool.description,
            "parameters": tool.parameters,
        },
    }


def execute(name: str, arguments: Dict[str, Any] | str) -> str:
    """Run a tool and return the text that goes back into the transcript as a tool result."""
    tool = TOOLS.get(str(name or "").strip())
    if tool is None:
        return f"Error: there is no tool named {name!r} in this request."

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}

    try:
        return tool.handler(**arguments)
    except TypeError as exc:
        required = ", ".join(tool.parameters.get("required", [])) or "no arguments"
        return f"Error: {tool.name} expects {required} ({exc})."
    except Exception as exc:  # a tool must not take the loop down with it
        return f"Error: {tool.name} failed ({exc})."
