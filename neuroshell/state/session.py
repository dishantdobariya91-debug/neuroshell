"""Workflow memory and session state store."""
from __future__ import annotations
import json, uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)
_SESSIONS: Dict[str, "WorkflowSession"] = {}


@dataclass
class WorkflowSession:
    session_id:    str
    workflow_name: str
    created_at:    str
    state:         Dict[str, Any] = field(default_factory=dict)
    step_outputs:  List[Dict]     = field(default_factory=list)
    is_complete:   bool           = False

    def set(self, key: str, value: Any) -> None:
        self.state[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.state.get(key, default)

    def record_step(self, step_name: str, output: Any, success: bool = True) -> None:
        self.step_outputs.append({
            "step": step_name, "output": output, "success": success,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self.state[f"step_{step_name}"] = output

    def get_step_output(self, step_name: str) -> Optional[Any]:
        return next((s["output"] for s in self.step_outputs if s["step"] == step_name), None)

    def get_context(self) -> Dict[str, Any]:
        return {**self.state, "session_id": self.session_id, "workflow_name": self.workflow_name}

    def complete(self) -> None:
        self.is_complete = True

    def to_dict(self) -> Dict[str, Any]:
        return {"session_id": self.session_id, "workflow": self.workflow_name,
                "created_at": self.created_at, "state": self.state,
                "steps": self.step_outputs, "is_complete": self.is_complete}


class SessionStore:
    def create_session(self, workflow_name: str,
                        initial_context: Optional[Dict] = None) -> WorkflowSession:
        s = WorkflowSession(
            session_id=str(uuid.uuid4())[:12], workflow_name=workflow_name,
            created_at=datetime.now(timezone.utc).isoformat(), state=initial_context or {},
        )
        _SESSIONS[s.session_id] = s
        logger.info("session_created", id=s.session_id, workflow=workflow_name)
        return s

    def get_session(self, session_id: str) -> Optional[WorkflowSession]:
        return _SESSIONS.get(session_id)

    def list_sessions(self) -> List[Dict]:
        return [s.to_dict() for s in _SESSIONS.values()]

    def delete_session(self, session_id: str) -> bool:
        return bool(_SESSIONS.pop(session_id, None))

    def save_to_disk(self, path: str = "") -> None:
        fpath = Path(path or (Path.home() / ".neuroshell" / "sessions.json"))
        fpath.parent.mkdir(parents=True, exist_ok=True)
        fpath.write_text(json.dumps({sid: s.to_dict() for sid, s in _SESSIONS.items()}, indent=2))

    def load_from_disk(self, path: str = "") -> int:
        fpath = Path(path or (Path.home() / ".neuroshell" / "sessions.json"))
        if not fpath.exists():
            return 0
        try:
            data = json.loads(fpath.read_text())
            for sid, d in data.items():
                _SESSIONS[sid] = WorkflowSession(
                    session_id=d["session_id"], workflow_name=d["workflow"],
                    created_at=d["created_at"], state=d.get("state", {}),
                    step_outputs=d.get("steps", []), is_complete=d.get("is_complete", False),
                )
            return len(data)
        except Exception as e:
            logger.warning("sessions_load_failed", error=str(e)); return 0


_store = SessionStore()
def get_session_store() -> SessionStore: return _store
