from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, UTC
from typing import Any


@dataclass
class Message:
    sender: str
    receiver: str
    intent: str
    payload: dict[str, Any]
    timestamp: str

    @staticmethod
    def build(sender: str, receiver: str, intent: str, payload: dict[str, Any]) -> "Message":
        return Message(
            sender=sender,
            receiver=receiver,
            intent=intent,
            payload=payload,
            timestamp=datetime.now(UTC).isoformat(),
        )


class A2ABus:
    def __init__(self) -> None:
        self.transcript: list[Message] = []

    def send(self, sender: str, receiver: str, intent: str, payload: dict[str, Any]) -> Message:
        msg = Message.build(sender=sender, receiver=receiver, intent=intent, payload=payload)
        self.transcript.append(msg)
        return msg

    def export(self) -> list[dict[str, Any]]:
        return [asdict(m) for m in self.transcript]
