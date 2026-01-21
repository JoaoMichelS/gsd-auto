"""Checkpoint management for state rollback.

Provides checkpoint/rollback mechanism for:
- Creating snapshots at key state transitions (RELY-04)
- Rolling back to previous state on failure
- Maintaining checkpoint history for debugging
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_settings
from .logging import get_logger
from .state import AgentState, StateManager

logger = get_logger(__name__)


@dataclass
class Checkpoint:
    """A snapshot of agent state at a point in time.

    Attributes:
        checkpoint_id: Unique identifier for this checkpoint.
        agent_id: ID of the agent this checkpoint belongs to.
        state: The agent state at checkpoint time.
        created_at: When this checkpoint was created.
        description: Optional description of the checkpoint.
        metadata: Additional metadata about the checkpoint.
    """
    checkpoint_id: str
    agent_id: str
    state: dict[str, Any]
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    description: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert checkpoint to dictionary for JSON serialization."""
        return {
            "checkpoint_id": self.checkpoint_id,
            "agent_id": self.agent_id,
            "state": self.state,
            "created_at": self.created_at,
            "description": self.description,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Checkpoint:
        """Create checkpoint from dictionary."""
        return cls(**data)


class CheckpointManager:
    """Manages checkpoints for state rollback.

    Checkpoints are stored in:
    - .planning/checkpoints/{agent_id}/{checkpoint_id}.json

    Usage:
        manager = CheckpointManager()
        state = AgentState(...)

        # Create checkpoint before risky operation
        checkpoint = manager.create_checkpoint(state, "before_task_execution")

        try:
            execute_risky_operation()
        except Exception:
            # Rollback on failure
            state = manager.rollback(state.agent_id, checkpoint.checkpoint_id)
    """

    def __init__(
        self,
        checkpoint_dir: Path | None = None,
        state_manager: StateManager | None = None,
        max_checkpoints_per_agent: int = 10,
    ) -> None:
        """Initialize checkpoint manager.

        Args:
            checkpoint_dir: Directory for checkpoint files.
            state_manager: StateManager for persisting rolled-back state.
            max_checkpoints_per_agent: Max checkpoints to keep per agent.
        """
        if checkpoint_dir is None:
            settings = get_settings()
            checkpoint_dir = settings.planning_dir / "checkpoints"

        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.state_manager = state_manager or StateManager()
        self.max_checkpoints = max_checkpoints_per_agent

    def _agent_dir(self, agent_id: str) -> Path:
        """Get checkpoint directory for an agent."""
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in agent_id)
        return self.checkpoint_dir / safe_id

    def _checkpoint_path(self, agent_id: str, checkpoint_id: str) -> Path:
        """Get path to checkpoint file."""
        safe_cp_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in checkpoint_id)
        return self._agent_dir(agent_id) / f"{safe_cp_id}.json"

    def create_checkpoint(
        self,
        state: AgentState,
        description: str | None = None,
        checkpoint_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Checkpoint:
        """Create a checkpoint of the current state.

        Args:
            state: Current agent state to checkpoint.
            description: Optional description.
            checkpoint_id: Optional ID (auto-generated if not provided).
            metadata: Optional additional metadata.

        Returns:
            Created Checkpoint.
        """
        if checkpoint_id is None:
            checkpoint_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")

        agent_dir = self._agent_dir(state.agent_id)
        agent_dir.mkdir(parents=True, exist_ok=True)

        checkpoint = Checkpoint(
            checkpoint_id=checkpoint_id,
            agent_id=state.agent_id,
            state=state.to_dict(),
            description=description,
            metadata=metadata or {},
        )

        path = self._checkpoint_path(state.agent_id, checkpoint_id)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(checkpoint.to_dict(), f, indent=2)

        logger.info(
            "Created checkpoint",
            agent_id=state.agent_id,
            checkpoint_id=checkpoint_id,
            description=description,
        )

        # Cleanup old checkpoints
        self._cleanup_old_checkpoints(state.agent_id)

        return checkpoint

    def load_checkpoint(self, agent_id: str, checkpoint_id: str) -> Checkpoint | None:
        """Load a specific checkpoint.

        Args:
            agent_id: Agent identifier.
            checkpoint_id: Checkpoint identifier.

        Returns:
            Checkpoint if found, None otherwise.
        """
        path = self._checkpoint_path(agent_id, checkpoint_id)
        if not path.exists():
            return None

        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return Checkpoint.from_dict(data)
        except Exception as e:
            logger.warning(f"Failed to load checkpoint: {e}")
            return None

    def list_checkpoints(self, agent_id: str) -> list[Checkpoint]:
        """List all checkpoints for an agent.

        Args:
            agent_id: Agent identifier.

        Returns:
            List of checkpoints, sorted by creation time (newest first).
        """
        agent_dir = self._agent_dir(agent_id)
        if not agent_dir.exists():
            return []

        checkpoints = []
        for path in agent_dir.glob("*.json"):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                checkpoints.append(Checkpoint.from_dict(data))
            except Exception as e:
                logger.warning(f"Failed to load checkpoint {path}: {e}")

        # Sort by created_at descending
        return sorted(checkpoints, key=lambda c: c.created_at, reverse=True)

    def get_latest_checkpoint(self, agent_id: str) -> Checkpoint | None:
        """Get the most recent checkpoint for an agent.

        Args:
            agent_id: Agent identifier.

        Returns:
            Latest checkpoint, or None if no checkpoints exist.
        """
        checkpoints = self.list_checkpoints(agent_id)
        return checkpoints[0] if checkpoints else None

    def rollback(
        self,
        agent_id: str,
        checkpoint_id: str | None = None,
        persist: bool = True,
    ) -> AgentState | None:
        """Rollback to a checkpoint.

        Args:
            agent_id: Agent identifier.
            checkpoint_id: Checkpoint to rollback to (latest if not specified).
            persist: Whether to save the rolled-back state.

        Returns:
            The restored AgentState, or None if checkpoint not found.
        """
        if checkpoint_id is None:
            checkpoint = self.get_latest_checkpoint(agent_id)
        else:
            checkpoint = self.load_checkpoint(agent_id, checkpoint_id)

        if checkpoint is None:
            logger.warning(
                "No checkpoint found for rollback",
                agent_id=agent_id,
                checkpoint_id=checkpoint_id,
            )
            return None

        state = AgentState.from_dict(checkpoint.state)

        if persist:
            self.state_manager.save_state(state)

        logger.info(
            "Rolled back to checkpoint",
            agent_id=agent_id,
            checkpoint_id=checkpoint.checkpoint_id,
            state_status=state.status.value,
        )

        return state

    def delete_checkpoint(self, agent_id: str, checkpoint_id: str) -> bool:
        """Delete a specific checkpoint.

        Args:
            agent_id: Agent identifier.
            checkpoint_id: Checkpoint identifier.

        Returns:
            True if deleted, False if not found.
        """
        path = self._checkpoint_path(agent_id, checkpoint_id)
        if path.exists():
            path.unlink()
            return True
        return False

    def clear_checkpoints(self, agent_id: str) -> int:
        """Delete all checkpoints for an agent.

        Args:
            agent_id: Agent identifier.

        Returns:
            Number of checkpoints deleted.
        """
        agent_dir = self._agent_dir(agent_id)
        if not agent_dir.exists():
            return 0

        count = 0
        for path in agent_dir.glob("*.json"):
            path.unlink()
            count += 1

        if agent_dir.exists() and not any(agent_dir.iterdir()):
            agent_dir.rmdir()

        return count

    def _cleanup_old_checkpoints(self, agent_id: str) -> None:
        """Remove old checkpoints exceeding max limit."""
        checkpoints = self.list_checkpoints(agent_id)
        if len(checkpoints) > self.max_checkpoints:
            # Delete oldest checkpoints
            for checkpoint in checkpoints[self.max_checkpoints:]:
                self.delete_checkpoint(agent_id, checkpoint.checkpoint_id)
                logger.debug(
                    "Cleaned up old checkpoint",
                    agent_id=agent_id,
                    checkpoint_id=checkpoint.checkpoint_id,
                )
