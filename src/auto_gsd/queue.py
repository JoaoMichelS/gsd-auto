"""Priority task queue for Auto-GSD orchestration.

Provides async priority queue with FIFO tie-breaking for same-priority tasks.
Implements COORD-01: Task queue with FIFO + priority support.
"""
import asyncio
import itertools
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from .logging import get_logger

logger = get_logger(__name__)


class Priority(IntEnum):
    """Task priority levels. Lower value = higher priority."""
    HIGH = 0
    NORMAL = 1
    LOW = 2


@dataclass(order=True)
class PrioritizedTask:
    """Wrapper for tasks with priority and ordering.

    Uses priority value first, then insertion counter for FIFO within same priority.
    Task itself is excluded from comparison to avoid comparing incomparable types.
    """
    priority: int
    counter: int = field(compare=True)
    task: Any = field(compare=False)


class PriorityTaskQueue:
    """Async priority queue with FIFO tie-breaking.

    Tasks are dequeued in priority order (HIGH=0 before NORMAL=1 before LOW=2).
    Within the same priority level, tasks are dequeued in FIFO order.

    Example:
        queue = PriorityTaskQueue()
        await queue.put("urgent", Priority.HIGH)
        await queue.put("normal", Priority.NORMAL)
        task = await queue.get()  # Returns "urgent"
    """

    def __init__(self, maxsize: int = 0) -> None:
        """Initialize priority queue.

        Args:
            maxsize: Maximum queue size. 0 means unlimited.
        """
        self._queue: asyncio.PriorityQueue[PrioritizedTask] = asyncio.PriorityQueue(maxsize)
        self._counter = itertools.count()

    async def put(self, task: Any, priority: Priority = Priority.NORMAL) -> None:
        """Add a task to the queue with given priority.

        Args:
            task: The task to enqueue (any object).
            priority: Task priority (defaults to NORMAL).
        """
        entry = PrioritizedTask(
            priority=priority.value,
            counter=next(self._counter),
            task=task,
        )
        await self._queue.put(entry)
        logger.debug(
            "Task enqueued",
            priority=priority.name,
            queue_size=self._queue.qsize(),
        )

    async def get(self) -> Any:
        """Get the highest priority task from the queue.

        Blocks until a task is available.

        Returns:
            The task object (not the wrapper).
        """
        entry = await self._queue.get()
        logger.debug(
            "Task dequeued",
            priority=Priority(entry.priority).name,
            queue_size=self._queue.qsize(),
        )
        return entry.task

    def task_done(self) -> None:
        """Mark a task as completed.

        Call this after processing a task retrieved via get().
        """
        self._queue.task_done()

    def qsize(self) -> int:
        """Return the current number of tasks in the queue."""
        return self._queue.qsize()

    def empty(self) -> bool:
        """Return True if the queue is empty."""
        return self._queue.empty()

    async def join(self) -> None:
        """Block until all tasks have been processed.

        A task is considered processed when task_done() is called after get().
        """
        await self._queue.join()
