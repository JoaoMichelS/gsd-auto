"""Tests for auto_gsd.checkpoint module."""
import pytest
import time

from auto_gsd.checkpoint import CheckpointManager, Checkpoint
from auto_gsd.state import StateManager, AgentState, AgentStatus


class TestCheckpointManager:
    """Test CheckpointManager functionality."""

    def test_create_checkpoint(self, tmp_path):
        """Can create a checkpoint."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")
        checkpoint = cp_mgr.create_checkpoint(state, "before_task")

        assert checkpoint.agent_id == "agent-1"
        assert checkpoint.description == "before_task"
        assert checkpoint.state["agent_id"] == "agent-1"

    def test_load_checkpoint(self, tmp_path):
        """Can load a checkpoint."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")
        checkpoint = cp_mgr.create_checkpoint(state, checkpoint_id="cp-1")

        loaded = cp_mgr.load_checkpoint("agent-1", "cp-1")
        assert loaded is not None
        assert loaded.checkpoint_id == "cp-1"

    def test_list_checkpoints(self, tmp_path):
        """Can list checkpoints for an agent."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")

        for i in range(3):
            time.sleep(0.01)  # Ensure different timestamps
            cp_mgr.create_checkpoint(state, checkpoint_id=f"cp-{i}")

        checkpoints = cp_mgr.list_checkpoints("agent-1")
        assert len(checkpoints) == 3
        # Should be sorted newest first
        assert checkpoints[0].checkpoint_id == "cp-2"

    def test_get_latest_checkpoint(self, tmp_path):
        """Can get most recent checkpoint."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")
        cp_mgr.create_checkpoint(state, checkpoint_id="old")
        time.sleep(0.01)
        cp_mgr.create_checkpoint(state, checkpoint_id="new")

        latest = cp_mgr.get_latest_checkpoint("agent-1")
        assert latest is not None
        assert latest.checkpoint_id == "new"

    def test_rollback_to_checkpoint(self, tmp_path):
        """Can rollback state to a checkpoint."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        # Initial state
        state = AgentState(
            agent_id="agent-1",
            agent_type="coder",
            status=AgentStatus.IDLE,
        )
        state_mgr.save_state(state)

        # Checkpoint before change
        cp_mgr.create_checkpoint(state, checkpoint_id="before")

        # Modify state
        state = state.update(status=AgentStatus.RUNNING, task_id="task-1")
        state_mgr.save_state(state)

        # Rollback
        restored = cp_mgr.rollback("agent-1", "before")

        assert restored is not None
        assert restored.status == AgentStatus.IDLE
        assert restored.task_id is None

        # State file should also be updated
        loaded = state_mgr.load_state("agent-1")
        assert loaded.status == AgentStatus.IDLE

    def test_rollback_to_latest(self, tmp_path):
        """Rollback without checkpoint_id uses latest."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(
            agent_id="agent-1",
            agent_type="coder",
            task_id="good-task",
        )
        cp_mgr.create_checkpoint(state, checkpoint_id="good")

        time.sleep(0.01)

        # Bad state (but we don't checkpoint it)
        bad_state = state.update(task_id="bad-task", error="something failed")
        state_mgr.save_state(bad_state)

        # Rollback to latest checkpoint
        restored = cp_mgr.rollback("agent-1")

        assert restored is not None
        assert restored.task_id == "good-task"
        assert restored.error is None

    def test_cleanup_old_checkpoints(self, tmp_path):
        """Old checkpoints are cleaned up."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
            max_checkpoints_per_agent=3,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")

        # Create 5 checkpoints
        for i in range(5):
            time.sleep(0.01)
            cp_mgr.create_checkpoint(state, checkpoint_id=f"cp-{i}")

        # Should only have 3 (newest)
        checkpoints = cp_mgr.list_checkpoints("agent-1")
        assert len(checkpoints) == 3
        assert "cp-4" in [c.checkpoint_id for c in checkpoints]
        assert "cp-0" not in [c.checkpoint_id for c in checkpoints]

    def test_delete_checkpoint(self, tmp_path):
        """Can delete specific checkpoint."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")
        cp_mgr.create_checkpoint(state, checkpoint_id="cp-1")

        assert cp_mgr.delete_checkpoint("agent-1", "cp-1") is True
        assert cp_mgr.load_checkpoint("agent-1", "cp-1") is None

    def test_clear_checkpoints(self, tmp_path):
        """Can clear all checkpoints for an agent."""
        state_mgr = StateManager(state_dir=tmp_path / "state")
        cp_mgr = CheckpointManager(
            checkpoint_dir=tmp_path / "checkpoints",
            state_manager=state_mgr,
        )

        state = AgentState(agent_id="agent-1", agent_type="coder")
        for i in range(3):
            cp_mgr.create_checkpoint(state, checkpoint_id=f"cp-{i}")

        count = cp_mgr.clear_checkpoints("agent-1")
        assert count == 3
        assert len(cp_mgr.list_checkpoints("agent-1")) == 0
