"""Shared JSON command envelope; no GPIO or Modbus dependencies."""
from datetime import datetime, timezone
from uuid import uuid4

COMMAND_TTL_SECONDS = 5


class CommandSession:
    def __init__(self):
        self.id = uuid4().hex
        self.last_id = None
        self.result = None
        self._seen = {}

    def begin(self, cmd):
        """Validate before dispatch. STOP is allowed without a current session."""
        command_id = cmd.get("CommandId")
        self.last_id = command_id if isinstance(command_id, str) else None
        self.result = "error"
        action = str(cmd.get("Action") or cmd.get("action") or "").strip().lower()
        if action == "stop":
            return
        if not isinstance(self.last_id, str) or not self.last_id:
            raise ValueError("CommandId fehlt – UI aktualisieren")
        if cmd.get("SessionId") != self.id:
            raise ValueError("Befehl gehört nicht zur aktuellen Backend-Sitzung")
        stamp = datetime.fromisoformat(cmd["TimestampUtc"])
        if stamp.tzinfo is None:
            raise ValueError("Befehlszeit ohne Zeitzone")
        now = datetime.now(timezone.utc)
        age = (now - stamp).total_seconds()
        if not -1 <= age <= COMMAND_TTL_SECONDS:
            raise ValueError("Befehl abgelaufen oder Uhrzeit ungültig")
        self._seen = {key: when for key, when in self._seen.items()
                      if (now - when).total_seconds() <= COMMAND_TTL_SECONDS + 1}
        if self.last_id in self._seen:
            raise ValueError("Befehls-ID bereits verarbeitet")
        self._seen[self.last_id] = now

    def snapshot(self):
        return dict(SessionId=self.id, LastCommandId=self.last_id, LastCommandResult=self.result)
