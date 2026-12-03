"""The transcript: one message at a time, exactly as it will be re-sent on the next request."""

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Turn:
    role: str
    content: str = ""
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    tool_call_id: str = ""
    name: str = ""
    note: str = ""          # the UI's annotation: finish reason, timing, "edited", tool result
    edited: bool = False

    def as_message(self) -> Dict[str, Any]:
        """The message dict the server sees for this turn."""
        message: Dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        if self.role == "tool":
            message["tool_call_id"] = self.tool_call_id
            message["name"] = self.name
        return message
