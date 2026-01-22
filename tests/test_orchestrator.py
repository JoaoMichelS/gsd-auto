"""Tests for Orchestrator state machine and coordination.

Tests cover:
- OrchestratorFSM state transitions
- Task dataclass serialization
- Orchestrator integration with queue/router
- Full workflow tests with mocks
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from statemachine.exceptions import TransitionNotAllowed

from auto_gsd.orchestrator import (
    Orchestrator,
    OrchestratorFSM,
    OrchestratorState,
    Task,
)
from auto_gsd.queue import Priority, PriorityTaskQueue
from auto_gsd.router import Classification, TaskCategory


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def mock_router():
    """Create a mock router that returns CODE classification."""
    router = MagicMock()
    router.classify = AsyncMock(
        return_value=Classification(
            category=TaskCategory.CODE,
            confidence=0.9,
            reasoning="Implementation task",
        )
    )
    router.should_escalate = MagicMock(return_value=False)
    return router


@pytest.fixture
def mock_router_design():
    """Create a mock router that returns DESIGN classification."""
    router = MagicMock()
    router.classify = AsyncMock(
        return_value=Classification(
            category=TaskCategory.DESIGN,
            confidence=0.85,
            reasoning="Architecture task",
        )
    )
    router.should_escalate = MagicMock(return_value=False)
    return router


@pytest.fixture
def mock_router_test():
    """Create a mock router that returns TEST classification."""
    router = MagicMock()
    router.classify = AsyncMock(
        return_value=Classification(
            category=TaskCategory.TEST,
            confidence=0.92,
            reasoning="Testing task",
        )
    )
    router.should_escalate = MagicMock(return_value=False)
    return router


@pytest.fixture
def queue():
    """Create a real priority queue."""
    return PriorityTaskQueue()


@pytest.fixture
def sample_task():
    """Create a sample task for testing."""
    return Task(id="task-001", description="Implement user login")


@pytest.fixture
def sample_task_dict():
    """Sample task as dictionary for deserialization tests."""
    return {
        "id": "task-002",
        "description": "Design API schema",
        "priority": "HIGH",
        "category": "design",
        "result": None,
        "error": None,
        "created_at": "2025-01-15T10:00:00+00:00",
    }


# ============================================================================
# OrchestratorFSM State Machine Tests
# ============================================================================


class TestOrchestratorFSM:
    """Test FSM state transitions."""

    def test_fsm_starts_in_idle(self, queue, mock_router):
        """OrchestratorFSM starts in idle state."""
        orchestrator = Orchestrator(queue, mock_router)
        assert orchestrator._fsm.current_state.id == "idle"

    def test_fsm_idle_to_classifying(self, queue, mock_router):
        """FSM transitions idle -> classifying via start()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        assert orchestrator._fsm.current_state.id == "classifying"

    def test_fsm_classifying_to_coding(self, queue, mock_router):
        """FSM transitions classifying -> coding via classify_code()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        assert orchestrator._fsm.current_state.id == "coding"

    def test_fsm_classifying_to_designing(self, queue, mock_router):
        """FSM transitions classifying -> designing via classify_design()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_design()
        assert orchestrator._fsm.current_state.id == "designing"

    def test_fsm_classifying_to_testing(self, queue, mock_router):
        """FSM transitions classifying -> testing via classify_test()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_test()
        assert orchestrator._fsm.current_state.id == "testing"

    def test_fsm_coding_to_evaluating(self, queue, mock_router):
        """FSM transitions coding -> evaluating via code_done()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        assert orchestrator._fsm.current_state.id == "evaluating"

    def test_fsm_evaluating_to_complete(self, queue, mock_router):
        """FSM transitions evaluating -> complete via eval_pass()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        orchestrator._fsm.eval_pass()
        assert orchestrator._fsm.current_state.id == "complete"

    def test_fsm_evaluating_to_escalating(self, queue, mock_router):
        """FSM transitions evaluating -> escalating via eval_fail()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        orchestrator._fsm.eval_fail()
        assert orchestrator._fsm.current_state.id == "escalating"

    def test_fsm_evaluating_to_classifying_retry(self, queue, mock_router):
        """FSM transitions evaluating -> classifying via eval_retry()."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        orchestrator._fsm.eval_retry()
        assert orchestrator._fsm.current_state.id == "classifying"

    def test_fsm_invalid_transition_raises(self, queue, mock_router):
        """Invalid transitions raise TransitionNotAllowed."""
        orchestrator = Orchestrator(queue, mock_router)
        # Cannot call classify_code from idle state
        with pytest.raises(TransitionNotAllowed):
            orchestrator._fsm.classify_code()

    def test_fsm_reset_from_complete(self, queue, mock_router):
        """reset() transitions from complete -> idle."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        orchestrator._fsm.eval_pass()
        assert orchestrator._fsm.current_state.id == "complete"

        orchestrator._fsm.reset()
        assert orchestrator._fsm.current_state.id == "idle"

    def test_fsm_reset_from_escalating(self, queue, mock_router):
        """reset() transitions from escalating -> idle."""
        orchestrator = Orchestrator(queue, mock_router)
        orchestrator._fsm.start()
        orchestrator._fsm.classify_code()
        orchestrator._fsm.code_done()
        orchestrator._fsm.eval_fail()
        assert orchestrator._fsm.current_state.id == "escalating"

        orchestrator._fsm.reset()
        assert orchestrator._fsm.current_state.id == "idle"


# ============================================================================
# Task Dataclass Tests
# ============================================================================


class TestTask:
    """Test Task dataclass operations."""

    def test_task_creation_with_defaults(self):
        """Task creation with minimal fields and defaults."""
        task = Task(id="task-001", description="Test task")
        assert task.id == "task-001"
        assert task.description == "Test task"
        assert task.priority == Priority.NORMAL
        assert task.category is None
        assert task.result is None
        assert task.error is None
        assert task.created_at is not None

    def test_task_to_dict_serialization(self, sample_task):
        """Task.to_dict serializes correctly."""
        data = sample_task.to_dict()
        assert data["id"] == "task-001"
        assert data["description"] == "Implement user login"
        assert data["priority"] == "NORMAL"
        assert data["category"] is None
        assert data["result"] is None
        assert data["error"] is None
        assert "created_at" in data

    def test_task_to_dict_with_category(self):
        """Task.to_dict serializes category value."""
        task = Task(
            id="task-001",
            description="Test",
            category=TaskCategory.CODE,
        )
        data = task.to_dict()
        assert data["category"] == "code"

    def test_task_from_dict_deserialization(self, sample_task_dict):
        """Task.from_dict deserializes correctly."""
        task = Task.from_dict(sample_task_dict)
        assert task.id == "task-002"
        assert task.description == "Design API schema"
        assert task.priority == Priority.HIGH
        assert task.category == TaskCategory.DESIGN
        assert task.created_at == "2025-01-15T10:00:00+00:00"

    def test_task_roundtrip(self, sample_task):
        """Task serializes and deserializes correctly."""
        data = sample_task.to_dict()
        restored = Task.from_dict(data)
        assert restored.id == sample_task.id
        assert restored.description == sample_task.description
        assert restored.priority == sample_task.priority


# ============================================================================
# Orchestrator Tests
# ============================================================================


class TestOrchestrator:
    """Test Orchestrator high-level API."""

    def test_state_property_returns_enum(self, queue, mock_router):
        """Orchestrator.state property returns OrchestratorState enum."""
        orchestrator = Orchestrator(queue, mock_router)
        assert orchestrator.state == OrchestratorState.IDLE
        assert isinstance(orchestrator.state, OrchestratorState)

    async def test_submit_task_adds_to_queue(self, queue, mock_router, sample_task):
        """submit_task adds task to queue."""
        orchestrator = Orchestrator(queue, mock_router)
        assert queue.empty()

        await orchestrator.submit_task(sample_task)

        assert queue.qsize() == 1

    async def test_process_next_transitions_through_classifying(
        self, queue, mock_router, sample_task
    ):
        """process_next transitions through classifying state."""
        orchestrator = Orchestrator(queue, mock_router)
        await orchestrator.submit_task(sample_task)

        task = await orchestrator.process_next()

        assert task is not None
        assert task.id == sample_task.id
        # Should be in a work state after classification
        assert orchestrator.state in [
            OrchestratorState.CODING,
            OrchestratorState.DESIGNING,
            OrchestratorState.TESTING,
        ]

    async def test_process_next_routes_to_correct_state_code(
        self, queue, mock_router, sample_task
    ):
        """process_next routes to CODING state for CODE category."""
        orchestrator = Orchestrator(queue, mock_router)
        await orchestrator.submit_task(sample_task)

        await orchestrator.process_next()

        assert orchestrator.state == OrchestratorState.CODING

    async def test_process_next_routes_to_correct_state_design(
        self, queue, mock_router_design, sample_task
    ):
        """process_next routes to DESIGNING state for DESIGN category."""
        orchestrator = Orchestrator(queue, mock_router_design)
        await orchestrator.submit_task(sample_task)

        await orchestrator.process_next()

        assert orchestrator.state == OrchestratorState.DESIGNING

    async def test_process_next_routes_to_correct_state_test(
        self, queue, mock_router_test, sample_task
    ):
        """process_next routes to TESTING state for TEST category."""
        orchestrator = Orchestrator(queue, mock_router_test)
        await orchestrator.submit_task(sample_task)

        await orchestrator.process_next()

        assert orchestrator.state == OrchestratorState.TESTING

    def test_should_escalate_false_before_max_retries(self, queue, mock_router):
        """should_escalate returns False before max_retries reached."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=3)
        orchestrator._retry_count = 2
        assert not orchestrator.should_escalate()

    def test_should_escalate_true_at_max_retries(self, queue, mock_router):
        """should_escalate returns True at max_retries."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=3)
        orchestrator._retry_count = 3
        assert orchestrator.should_escalate()

    def test_should_escalate_true_after_max_retries(self, queue, mock_router):
        """should_escalate returns True after max_retries exceeded."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=3)
        orchestrator._retry_count = 5
        assert orchestrator.should_escalate()

    async def test_reset_clears_state(self, queue, mock_router, sample_task):
        """reset() resets FSM and clears retry count."""
        orchestrator = Orchestrator(queue, mock_router)
        await orchestrator.submit_task(sample_task)
        await orchestrator.process_next()
        orchestrator.complete_work("result")
        orchestrator.evaluate_pass()

        orchestrator.reset()

        assert orchestrator.state == OrchestratorState.IDLE
        assert orchestrator._retry_count == 0
        assert orchestrator._current_task is None

    def test_get_state_info_structure(self, queue, mock_router):
        """get_state_info returns expected structure."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=5)
        info = orchestrator.get_state_info()

        assert "state" in info
        assert info["state"] == "idle"
        assert "current_task" in info
        assert info["current_task"] is None
        assert "retry_count" in info
        assert info["retry_count"] == 0
        assert "max_retries" in info
        assert info["max_retries"] == 5
        assert "queue_size" in info
        assert info["queue_size"] == 0

    async def test_get_state_info_with_task(self, queue, mock_router, sample_task):
        """get_state_info includes task info when processing."""
        orchestrator = Orchestrator(queue, mock_router)
        await orchestrator.submit_task(sample_task)
        await orchestrator.process_next()

        info = orchestrator.get_state_info()

        assert info["current_task"] is not None
        assert info["current_task"]["id"] == sample_task.id

    async def test_process_next_returns_none_when_not_idle(
        self, queue, mock_router, sample_task
    ):
        """process_next returns None if not in idle state."""
        orchestrator = Orchestrator(queue, mock_router)
        await orchestrator.submit_task(sample_task)
        await orchestrator.process_next()

        # Now in CODING state, should return None
        result = await orchestrator.process_next()
        assert result is None

    async def test_process_next_returns_none_for_empty_queue(
        self, queue, mock_router
    ):
        """process_next returns None for empty queue."""
        orchestrator = Orchestrator(queue, mock_router)
        result = await orchestrator.process_next()
        assert result is None


# ============================================================================
# Integration Tests
# ============================================================================


class TestOrchestratorIntegration:
    """Integration tests for full workflows."""

    async def test_full_flow_submit_classify_complete(
        self, queue, mock_router, sample_task
    ):
        """Full flow: submit -> classify -> route -> evaluate -> complete."""
        orchestrator = Orchestrator(queue, mock_router)

        # Submit task
        await orchestrator.submit_task(sample_task)
        assert orchestrator.state == OrchestratorState.IDLE

        # Process - triggers classification and routing
        task = await orchestrator.process_next()
        assert task is not None
        assert orchestrator.state == OrchestratorState.CODING
        assert task.category == TaskCategory.CODE

        # Complete work
        orchestrator.complete_work(result={"status": "success"})
        assert orchestrator.state == OrchestratorState.EVALUATING

        # Pass evaluation
        orchestrator.evaluate_pass()
        assert orchestrator.state == OrchestratorState.COMPLETE
        assert task.result == {"status": "success"}

        # Reset for next task
        orchestrator.reset()
        assert orchestrator.state == OrchestratorState.IDLE

    async def test_retry_flow(self, queue, mock_router, sample_task):
        """Retry flow: fail -> retry -> classify again."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=3)

        await orchestrator.submit_task(sample_task)
        await orchestrator.process_next()
        orchestrator.complete_work()

        # First failure - should retry
        orchestrator.evaluate_fail()
        assert orchestrator.state == OrchestratorState.CLASSIFYING
        assert orchestrator._retry_count == 1

        # Continue through classification again
        orchestrator._fsm.classify_code()
        orchestrator.complete_work()

        # Second failure
        orchestrator.evaluate_fail()
        assert orchestrator.state == OrchestratorState.CLASSIFYING
        assert orchestrator._retry_count == 2

    async def test_escalation_after_max_retries(
        self, queue, mock_router, sample_task
    ):
        """Escalation flow: max retries reached -> escalating state."""
        orchestrator = Orchestrator(queue, mock_router, max_retries=2)

        await orchestrator.submit_task(sample_task)
        await orchestrator.process_next()
        orchestrator.complete_work()

        # First failure - retry
        orchestrator.evaluate_fail()
        assert orchestrator.state == OrchestratorState.CLASSIFYING
        assert orchestrator._retry_count == 1

        # Process retry
        orchestrator._fsm.classify_code()
        orchestrator.complete_work()

        # Second failure - escalate
        orchestrator.evaluate_fail()
        assert orchestrator.state == OrchestratorState.ESCALATING
        assert orchestrator._retry_count == 2

    async def test_multiple_tasks_sequential(self, queue, mock_router):
        """Process multiple tasks sequentially."""
        orchestrator = Orchestrator(queue, mock_router)

        task1 = Task(id="task-001", description="First task")
        task2 = Task(id="task-002", description="Second task")

        await orchestrator.submit_task(task1)
        await orchestrator.submit_task(task2)

        # Process first task
        t1 = await orchestrator.process_next()
        assert t1.id == "task-001"
        orchestrator.complete_work()
        orchestrator.evaluate_pass()
        orchestrator.reset()

        # Process second task
        t2 = await orchestrator.process_next()
        assert t2.id == "task-002"
        orchestrator.complete_work()
        orchestrator.evaluate_pass()

    async def test_priority_ordering(self, queue, mock_router):
        """Higher priority tasks are processed first."""
        orchestrator = Orchestrator(queue, mock_router)

        task_low = Task(id="low", description="Low priority", priority=Priority.LOW)
        task_high = Task(id="high", description="High priority", priority=Priority.HIGH)
        task_normal = Task(id="normal", description="Normal priority", priority=Priority.NORMAL)

        # Submit in reverse priority order
        await orchestrator.submit_task(task_low)
        await orchestrator.submit_task(task_normal)
        await orchestrator.submit_task(task_high)

        # Should get high priority first
        t = await orchestrator.process_next()
        assert t.id == "high"
        orchestrator.complete_work()
        orchestrator.evaluate_pass()
        orchestrator.reset()

        # Then normal
        t = await orchestrator.process_next()
        assert t.id == "normal"
        orchestrator.complete_work()
        orchestrator.evaluate_pass()
        orchestrator.reset()

        # Then low
        t = await orchestrator.process_next()
        assert t.id == "low"

    async def test_complete_work_from_invalid_state_raises(
        self, queue, mock_router
    ):
        """complete_work from invalid state raises ValueError."""
        orchestrator = Orchestrator(queue, mock_router)

        with pytest.raises(ValueError, match="Cannot complete work from state"):
            orchestrator.complete_work()
