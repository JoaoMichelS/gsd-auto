"""Orchestrator state machine for Auto-GSD task coordination.

Provides the central coordinator for managing task routing and agent lifecycle.
Implements COORD-06: Autonomous execution loop with state machine transitions.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed

from .logging import get_logger
from .queue import Priority, PriorityTaskQueue
from .router import Classification, TaskCategory, TaskRouter
from .state import StateManager
from .tracing import trace_span

logger = get_logger(__name__)


class OrchestratorState(str, Enum):
    """Orchestrator lifecycle states.

    Values are lowercase strings for JSON serialization compatibility.
    """

    IDLE = "idle"
    CLASSIFYING = "classifying"
    DESIGNING = "designing"
    CODING = "coding"
    TESTING = "testing"
    EVALUATING = "evaluating"
    COMPLETE = "complete"
    ESCALATING = "escalating"


@dataclass
class Task:
    """A task to be processed by the orchestrator.

    Attributes:
        id: Unique task identifier.
        description: Human-readable task description.
        priority: Task priority level.
        category: Assigned category after classification (None before).
        result: Execution result (set after completion).
        error: Error message if execution failed.
        created_at: ISO timestamp when task was created.
    """

    id: str
    description: str
    priority: Priority = Priority.NORMAL
    category: TaskCategory | None = None
    result: Any = None
    error: str | None = None
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert task to dictionary for JSON serialization."""
        return {
            "id": self.id,
            "description": self.description,
            "priority": self.priority.name,
            "category": self.category.value if self.category else None,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        """Create task from dictionary.

        Args:
            data: Dictionary with task fields.

        Returns:
            Task instance.
        """
        data = data.copy()

        # Parse priority
        if "priority" in data and isinstance(data["priority"], str):
            data["priority"] = Priority[data["priority"]]

        # Parse category
        if "category" in data and data["category"] is not None:
            if isinstance(data["category"], str):
                data["category"] = TaskCategory(data["category"])

        return cls(**data)


class OrchestratorFSM(StateMachine):
    """Finite state machine for orchestrator lifecycle.

    Defines valid states and transitions for task processing.
    Uses python-statemachine for transition enforcement.

    State flow:
        idle -> classifying -> (designing|coding|testing) -> evaluating
        evaluating -> (complete|escalating|classifying)

    Transitions:
        start: idle -> classifying
        classify_*: classifying -> (designing|coding|testing)
        *_done: (designing|coding|testing) -> evaluating
        eval_*: evaluating -> (complete|escalating|classifying)
        reset: (complete|escalating) -> idle
    """

    # States
    # Note: complete and escalating are not marked as final because
    # we need the reset transition back to idle. They are semantically
    # final states for task processing but not FSM-final.
    idle = State(initial=True)
    classifying = State()
    designing = State()
    coding = State()
    testing = State()
    evaluating = State()
    complete = State()
    escalating = State()

    # Transitions from idle
    start = idle.to(classifying)

    # Transitions from classifying based on category
    classify_design = classifying.to(designing)
    classify_code = classifying.to(coding)
    classify_test = classifying.to(testing)

    # Work phase to evaluation
    design_done = designing.to(evaluating)
    code_done = coding.to(evaluating)
    test_done = testing.to(evaluating)

    # Evaluation outcomes
    eval_pass = evaluating.to(complete)
    eval_fail = evaluating.to(escalating)
    eval_retry = evaluating.to(classifying)

    # Reset from final states
    reset = complete.to(idle) | escalating.to(idle)

    def __init__(self, orchestrator: Orchestrator) -> None:
        """Initialize FSM with reference to orchestrator.

        Args:
            orchestrator: Parent Orchestrator instance for callbacks.
        """
        self._orchestrator = orchestrator
        super().__init__()

    def on_enter_state(self, target: State, event: str) -> None:
        """Log state entry and update orchestrator state.

        Args:
            target: The state being entered.
            event: The event/transition that caused this entry.
        """
        state_name = target.id if target else "unknown"
        # Safely get task_id - may be None during initialization
        task_id = None
        if hasattr(self._orchestrator, "_current_task") and self._orchestrator._current_task:
            task_id = self._orchestrator._current_task.id
        logger.info(
            "FSM state entered",
            state=state_name,
            event=event,
            task_id=task_id,
        )

    def on_exit_state(self, source: State, event: str) -> None:
        """Log state exit.

        Args:
            source: The state being exited.
            event: The event/transition causing the exit.
        """
        state_name = source.id if source else "unknown"
        logger.debug(
            "FSM state exited",
            state=state_name,
            event=event,
        )


class Orchestrator:
    """High-level orchestrator coordinating task processing.

    Integrates queue, router, and state machine to manage the
    autonomous execution loop for tasks.

    Usage:
        queue = PriorityTaskQueue()
        router = TaskRouter(cli)
        orchestrator = Orchestrator(queue, router)

        # Submit tasks
        await orchestrator.submit_task(task)

        # Process tasks
        while task := await orchestrator.process_next():
            # Handle task based on orchestrator.state
            ...
    """

    def __init__(
        self,
        queue: PriorityTaskQueue,
        router: TaskRouter,
        state_manager: StateManager | None = None,
        max_retries: int = 3,
    ) -> None:
        """Initialize orchestrator.

        Args:
            queue: Priority task queue for task management.
            router: Task router for classification.
            state_manager: Optional state manager for persistence.
            max_retries: Maximum retry attempts before escalation.
        """
        self._queue = queue
        self._router = router
        self._state_manager = state_manager
        self._max_retries = max_retries
        self._fsm = OrchestratorFSM(self)
        self._current_task: Task | None = None
        self._retry_count = 0

    @property
    def state(self) -> OrchestratorState:
        """Get current orchestrator state as enum.

        Returns:
            Current OrchestratorState value.
        """
        # Map FSM state ID to enum
        current_state_id = self._fsm.current_state.id
        return OrchestratorState(current_state_id)

    @property
    def current_task(self) -> Task | None:
        """Get the task currently being processed.

        Returns:
            Current Task or None if idle.
        """
        return self._current_task

    @property
    def retry_count(self) -> int:
        """Get current retry count for the task.

        Returns:
            Number of retries attempted.
        """
        return self._retry_count

    async def submit_task(self, task: Task) -> None:
        """Add a task to the processing queue.

        Args:
            task: Task to submit for processing.
        """
        with trace_span("submit_task", task_id=task.id, priority=task.priority.name):
            await self._queue.put(task, task.priority)
            logger.info(
                "Task submitted",
                task_id=task.id,
                priority=task.priority.name,
                queue_size=self._queue.qsize(),
            )

    async def process_next(self, timeout: float = 0.0) -> Task | None:
        """Get and process the next task from the queue.

        Transitions through classifying state and routes to
        appropriate work state based on classification.

        Args:
            timeout: Seconds to wait for a task (0 = no wait, return None if empty).

        Returns:
            The task being processed, or None if queue is empty.
        """
        # Require idle state to process next
        if self.state != OrchestratorState.IDLE:
            logger.warning(
                "Cannot process next task",
                reason="not in idle state",
                current_state=self.state.value,
            )
            return None

        # Get task from queue with optional timeout
        with trace_span("get_next_task"):
            if timeout > 0:
                try:
                    self._current_task = await asyncio.wait_for(
                        self._queue.get(), timeout=timeout
                    )
                except asyncio.TimeoutError:
                    return None
            elif self._queue.empty():
                return None
            else:
                self._current_task = await self._queue.get()

        task = self._current_task

        # Start processing - transition to classifying
        with trace_span("classify_task", task_id=task.id):
            self._fsm.start()

            # Classify the task
            try:
                classification = await self._router.classify(task.description)
                task.category = classification.category

                logger.info(
                    "Task classified",
                    task_id=task.id,
                    category=classification.category.value,
                    confidence=classification.confidence,
                )

                # Route based on category
                self._route_by_category(classification)

            except Exception as e:
                logger.error(
                    "Classification failed",
                    task_id=task.id,
                    error=str(e),
                )
                task.error = str(e)
                # Stay in classifying state for retry handling

        return task

    def _route_by_category(self, classification: Classification) -> None:
        """Transition to appropriate work state based on classification.

        Args:
            classification: The classification result.
        """
        category = classification.category

        if self._router.should_escalate(classification):
            logger.warning(
                "Low confidence classification",
                category=category.value,
                confidence=classification.confidence,
            )
            # For now, still route but mark for review
            # Future: could add escalation state

        # Transition to work state
        if category == TaskCategory.DESIGN:
            self._fsm.classify_design()
        elif category == TaskCategory.CODE:
            self._fsm.classify_code()
        elif category == TaskCategory.TEST:
            self._fsm.classify_test()
        else:
            # DOCS and UNKNOWN default to CODE
            self._fsm.classify_code()

    def complete_work(self, result: Any = None) -> None:
        """Mark current work phase as done and transition to evaluating.

        Args:
            result: Optional result from the work phase.
        """
        if self._current_task:
            self._current_task.result = result

        # Transition based on current state
        if self.state == OrchestratorState.DESIGNING:
            self._fsm.design_done()
        elif self.state == OrchestratorState.CODING:
            self._fsm.code_done()
        elif self.state == OrchestratorState.TESTING:
            self._fsm.test_done()
        else:
            raise ValueError(
                f"Cannot complete work from state {self.state.value}"
            )

    def evaluate_pass(self) -> None:
        """Mark evaluation as passed and transition to complete."""
        with trace_span(
            "evaluate_pass",
            task_id=self._current_task.id if self._current_task else None,
        ):
            self._fsm.eval_pass()
            logger.info(
                "Task completed successfully",
                task_id=self._current_task.id if self._current_task else None,
            )

    def evaluate_fail(self) -> None:
        """Mark evaluation as failed and transition to escalating."""
        self._retry_count += 1

        if self.should_escalate():
            with trace_span(
                "evaluate_fail",
                task_id=self._current_task.id if self._current_task else None,
                retry_count=self._retry_count,
            ):
                self._fsm.eval_fail()
                logger.warning(
                    "Task escalated after max retries",
                    task_id=self._current_task.id if self._current_task else None,
                    retry_count=self._retry_count,
                )
        else:
            # Retry - go back to classifying
            with trace_span(
                "evaluate_retry",
                task_id=self._current_task.id if self._current_task else None,
                retry_count=self._retry_count,
            ):
                self._fsm.eval_retry()
                logger.info(
                    "Task retry",
                    task_id=self._current_task.id if self._current_task else None,
                    retry_count=self._retry_count,
                )

    def should_escalate(self) -> bool:
        """Check if retry count has exceeded maximum.

        Returns:
            True if max_retries reached and task should escalate.
        """
        return self._retry_count >= self._max_retries

    def reset(self) -> None:
        """Reset orchestrator to idle state for next task.

        Clears current task and retry count.
        """
        with trace_span("reset"):
            self._fsm.reset()
            self._current_task = None
            self._retry_count = 0
            logger.info("Orchestrator reset to idle")

    def get_state_info(self) -> dict[str, Any]:
        """Get current orchestrator state information.

        Returns:
            Dictionary with state, task, and retry information.
        """
        return {
            "state": self.state.value,
            "current_task": self._current_task.to_dict() if self._current_task else None,
            "retry_count": self._retry_count,
            "max_retries": self._max_retries,
            "queue_size": self._queue.qsize(),
        }


# Re-export TransitionNotAllowed for external use
__all__ = [
    "Orchestrator",
    "OrchestratorFSM",
    "OrchestratorState",
    "Task",
    "TransitionNotAllowed",
]
