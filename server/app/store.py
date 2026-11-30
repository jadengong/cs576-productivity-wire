from threading import Lock
from uuid import UUID

from app.models import TriggerEvent


class EventStore:
    """Thread-safe in-memory storage used by the initial prototype."""

    def __init__(self) -> None:
        self._events: dict[UUID, TriggerEvent] = {}
        self._lock = Lock()

    def add(self, event: TriggerEvent) -> None:
        with self._lock:
            self._events[event.event_id] = event

    def update(self, event_id: UUID, **fields) -> None:
        with self._lock:
            self._events[event_id] = self._events[event_id].model_copy(update=fields)

    def list(self) -> list[TriggerEvent]:
        with self._lock:
            return list(reversed(self._events.values()))

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


event_store = EventStore()

