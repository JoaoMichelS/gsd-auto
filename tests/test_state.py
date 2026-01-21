"""Tests for auto_gsd.state module."""
import pytest
from pathlib import Path

from auto_gsd.state import StateManager, AgentState, AgentStatus


class TestAgentState:
    """Test AgentState dataclass."""

    def test_create_state(self):
        """Can create state with required fields."""
        state = AgentState(agent_id="test-123", agent_type="coder")
        assert state.agent_id == "test-123"
        assert state.agent_type == "coder"
        assert state.status == AgentStatus.IDLE

    def test_state_to_dict(self):
        """State converts to dict correctly."""
        state = AgentState(
            agent_id="test-123",
            agent_type="coder",
            status=AgentStatus.RUNNING,
        )
        data = state.to_dict()
        assert data["agent_id"] == "test-123"
        assert data["status"] == "running"

    def test_state_from_dict(self):
        """State loads from dict correctly."""
        data = {
            "agent_id": "test-123",
            "agent_type": "coder",
            "status": "completed",
            "created_at": "2026-01-21T00:00:00+00:00",
            "updated_at": "2026-01-21T00:00:00+00:00",
            "context": {},
            "task_id": None,
            "phase": None,
            "plan": None,
            "error": None,
        }
        state = AgentState.from_dict(data)
        assert state.agent_id == "test-123"
        assert state.status == AgentStatus.COMPLETED

    def test_state_update(self):
        """State.update() creates new state with updated timestamp."""
        state = AgentState(agent_id="test-123", agent_type="coder")
        original_updated = state.updated_at

        import time
        time.sleep(0.01)

        new_state = state.update(status=AgentStatus.RUNNING, task_id="task-1")

        assert new_state.status == AgentStatus.RUNNING
        assert new_state.task_id == "task-1"
        assert new_state.updated_at > original_updated
        # Original unchanged
        assert state.status == AgentStatus.IDLE


class TestStateManager:
    """Test StateManager persistence."""

    def test_create_and_save_state(self, tmp_path):
        """Can create and save state."""
        manager = StateManager(state_dir=tmp_path / "state")
        state = manager.create_state("agent-1", "coder")
        manager.save_state(state)

        assert (tmp_path / "state" / "agent-1.json").exists()

    def test_load_state(self, tmp_path):
        """Can load persisted state."""
        manager = StateManager(state_dir=tmp_path / "state")
        state = manager.create_state("agent-1", "coder", task_id="task-1")
        manager.save_state(state)

        loaded = manager.load_state("agent-1")
        assert loaded is not None
        assert loaded.agent_id == "agent-1"
        assert loaded.task_id == "task-1"

    def test_load_nonexistent_state(self, tmp_path):
        """Loading nonexistent state returns None."""
        manager = StateManager(state_dir=tmp_path / "state")
        loaded = manager.load_state("nonexistent")
        assert loaded is None

    def test_delete_state(self, tmp_path):
        """Can delete state."""
        manager = StateManager(state_dir=tmp_path / "state")
        state = manager.create_state("agent-1", "coder")
        manager.save_state(state)

        assert manager.delete_state("agent-1") is True
        assert manager.load_state("agent-1") is None

    def test_list_states(self, tmp_path):
        """Can list all states."""
        manager = StateManager(state_dir=tmp_path / "state")

        for i in range(3):
            state = manager.create_state(f"agent-{i}", "coder")
            manager.save_state(state)

        states = manager.list_states()
        assert len(states) == 3

    def test_find_active_states(self, tmp_path):
        """Can find active (resumable) states."""
        manager = StateManager(state_dir=tmp_path / "state")

        # Active states
        state1 = manager.create_state("agent-1", "coder", status=AgentStatus.RUNNING)
        manager.save_state(state1)

        state2 = manager.create_state("agent-2", "coder", status=AgentStatus.PAUSED)
        manager.save_state(state2)

        # Completed state (not active)
        state3 = manager.create_state("agent-3", "coder", status=AgentStatus.COMPLETED)
        manager.save_state(state3)

        active = manager.find_active_states()
        assert len(active) == 2
        assert all(s.status in {AgentStatus.RUNNING, AgentStatus.PAUSED} for s in active)

    def test_state_survives_restart(self, tmp_path):
        """State persists across manager instances (simulating restart)."""
        state_dir = tmp_path / "state"

        # First "session"
        manager1 = StateManager(state_dir=state_dir)
        state = manager1.create_state(
            "agent-1", "coder",
            status=AgentStatus.RUNNING,
            task_id="task-42",
        )
        manager1.save_state(state)

        # "Restart" - new manager instance
        manager2 = StateManager(state_dir=state_dir)
        loaded = manager2.load_state("agent-1")

        assert loaded is not None
        assert loaded.status == AgentStatus.RUNNING
        assert loaded.task_id == "task-42"

    def test_sanitizes_agent_id(self, tmp_path):
        """Agent IDs with special chars are sanitized for filesystem."""
        manager = StateManager(state_dir=tmp_path / "state")
        state = manager.create_state("agent/with:special*chars", "coder")
        manager.save_state(state)

        # Should create file with sanitized name
        files = list((tmp_path / "state").glob("*.json"))
        assert len(files) == 1
        assert "/" not in files[0].name
        assert ":" not in files[0].name
