"""State management with file-based persistence.

Provides JSON file persistence for agent state, enabling:
- State recovery after process restart (RELY-03)
- State inspection for debugging
- State sharing between processes
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from .config import get_settings
from .logging import get_logger

logger = get_logger(__name__)


class AgentStatus(str, Enum):
    """Agent lifecycle status."""
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


@dataclass
class AgentState:
    """State for a single agent execution.

    Attributes:
        agent_id: Unique identifier for this agent instance.
        agent_type: Type of agent (router, coder, qa, design).
        status: Current lifecycle status.
        task_id: ID of the task being executed (if any).
        phase: Current phase (if applicable).
        plan: Current plan (if applicable).
        created_at: When this state was created.
        updated_at: When this state was last updated.
        context: Additional context data for the agent.
        error: Error message if status is FAILED.
    """
    agent_id: str
    agent_type: str
    status: AgentStatus = AgentStatus.IDLE
    task_id: str | None = None
    phase: str | None = None
    plan: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    context: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert state to dictionary for JSON serialization."""
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentState:
        """Create state from dictionary."""
        data = data.copy()
        if "status" in data:
            data["status"] = AgentStatus(data["status"])
        return cls(**data)

    def update(self, **kwargs: Any) -> AgentState:
        """Create updated copy of state with new timestamp."""
        data = self.to_dict()
        data.update(kwargs)
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        return AgentState.from_dict(data)


class StateManager:
    """Manages persistent agent state.

    State is stored as JSON files in the planning directory:
    - .planning/state/{agent_id}.json

    Usage:
        manager = StateManager()
        state = manager.create_state("agent-123", "coder")
        state = state.update(status=AgentStatus.RUNNING)
        manager.save_state(state)

        # After restart
        state = manager.load_state("agent-123")
    """

    def __init__(self, state_dir: Path | None = None) -> None:
        """Initialize state manager.

        Args:
            state_dir: Directory for state files. Defaults to .planning/state/
        """
        if state_dir is None:
            settings = get_settings()
            state_dir = settings.planning_dir / "state"

        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)

    def _state_path(self, agent_id: str) -> Path:
        """Get path to state file for an agent."""
        # Sanitize agent_id for filesystem
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in agent_id)
        return self.state_dir / f"{safe_id}.json"

    def create_state(self, agent_id: str, agent_type: str, **kwargs: Any) -> AgentState:
        """Create a new agent state.

        Args:
            agent_id: Unique identifier for the agent.
            agent_type: Type of agent (router, coder, qa, design).
            **kwargs: Additional state attributes.

        Returns:
            New AgentState instance (not yet persisted).
        """
        state = AgentState(agent_id=agent_id, agent_type=agent_type, **kwargs)
        logger.info(
            "Created agent state",
            agent_id=agent_id,
            agent_type=agent_type,
        )
        return state

    def save_state(self, state: AgentState) -> None:
        """Persist state to disk.

        Args:
            state: State to save.
        """
        path = self._state_path(state.agent_id)
        data = state.to_dict()

        # Write atomically using temp file
        temp_path = path.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            temp_path.replace(path)
            logger.debug(
                "Saved agent state",
                agent_id=state.agent_id,
                path=str(path),
            )
        except Exception:
            if temp_path.exists():
                temp_path.unlink()
            raise

    def load_state(self, agent_id: str) -> AgentState | None:
        """Load state from disk.

        Args:
            agent_id: Agent identifier.

        Returns:
            AgentState if found, None otherwise.
        """
        path = self._state_path(agent_id)
        if not path.exists():
            return None

        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            state = AgentState.from_dict(data)
            logger.debug(
                "Loaded agent state",
                agent_id=agent_id,
                status=state.status.value,
            )
            return state
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.warning(
                "Failed to load state",
                agent_id=agent_id,
                error=str(e),
            )
            return None

    def delete_state(self, agent_id: str) -> bool:
        """Delete state file.

        Args:
            agent_id: Agent identifier.

        Returns:
            True if deleted, False if not found.
        """
        path = self._state_path(agent_id)
        if path.exists():
            path.unlink()
            logger.debug("Deleted agent state", agent_id=agent_id)
            return True
        return False

    def list_states(self) -> list[AgentState]:
        """List all persisted states.

        Returns:
            List of AgentState objects.
        """
        states = []
        for path in self.state_dir.glob("*.json"):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                states.append(AgentState.from_dict(data))
            except Exception as e:
                logger.warning(f"Failed to load state from {path}: {e}")
        return states

    def find_active_states(self) -> list[AgentState]:
        """Find states that are not completed/failed.

        Returns:
            List of states that may need resuming.
        """
        active_statuses = {AgentStatus.IDLE, AgentStatus.RUNNING, AgentStatus.PAUSED}
        return [s for s in self.list_states() if s.status in active_statuses]
