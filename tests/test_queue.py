"""Tests for priority task queue."""
import pytest

from auto_gsd.queue import Priority, PrioritizedTask, PriorityTaskQueue


@pytest.fixture
def anyio_backend():
    return "asyncio"


class TestPriorityEnum:
    """Tests for Priority enum."""

    def test_priority_values(self):
        """Priority values follow HIGH=0, NORMAL=1, LOW=2."""
        assert Priority.HIGH == 0
        assert Priority.NORMAL == 1
        assert Priority.LOW == 2

    def test_priority_ordering(self):
        """Higher priority (lower value) compares less than lower priority."""
        assert Priority.HIGH < Priority.NORMAL
        assert Priority.NORMAL < Priority.LOW
        assert Priority.HIGH < Priority.LOW


class TestPrioritizedTask:
    """Tests for PrioritizedTask dataclass."""

    def test_ordering_by_priority(self):
        """Tasks with different priorities order by priority."""
        high = PrioritizedTask(priority=0, counter=1, task="high")
        normal = PrioritizedTask(priority=1, counter=0, task="normal")

        assert high < normal

    def test_ordering_by_counter_same_priority(self):
        """Tasks with same priority order by counter (FIFO)."""
        first = PrioritizedTask(priority=1, counter=0, task="first")
        second = PrioritizedTask(priority=1, counter=1, task="second")

        assert first < second

    def test_task_excluded_from_comparison(self):
        """Task field is excluded from comparison."""
        # These should compare equal since priority and counter match
        task1 = PrioritizedTask(priority=1, counter=5, task="alpha")
        task2 = PrioritizedTask(priority=1, counter=5, task="beta")

        assert task1 == task2


class TestPriorityTaskQueue:
    """Tests for PriorityTaskQueue class."""

    @pytest.mark.anyio
    async def test_put_get_basic(self):
        """Basic put and get flow works."""
        queue = PriorityTaskQueue()

        await queue.put("task1")
        result = await queue.get()

        assert result == "task1"

    @pytest.mark.anyio
    async def test_default_priority_is_normal(self):
        """Default priority is NORMAL when not specified."""
        queue = PriorityTaskQueue()

        # Put without priority should use NORMAL
        await queue.put("task")

        # Verify by putting HIGH priority after - it should come out first
        await queue.put("high", Priority.HIGH)

        # HIGH priority comes first even though added second
        assert await queue.get() == "high"
        assert await queue.get() == "task"

    @pytest.mark.anyio
    async def test_priority_ordering(self):
        """Tasks dequeue in priority order (HIGH before NORMAL before LOW)."""
        queue = PriorityTaskQueue()

        await queue.put("low", Priority.LOW)
        await queue.put("normal", Priority.NORMAL)
        await queue.put("high", Priority.HIGH)

        assert await queue.get() == "high"
        assert await queue.get() == "normal"
        assert await queue.get() == "low"

    @pytest.mark.anyio
    async def test_fifo_within_same_priority(self):
        """Tasks with same priority dequeue in FIFO order."""
        queue = PriorityTaskQueue()

        await queue.put("first", Priority.NORMAL)
        await queue.put("second", Priority.NORMAL)
        await queue.put("third", Priority.NORMAL)

        assert await queue.get() == "first"
        assert await queue.get() == "second"
        assert await queue.get() == "third"

    @pytest.mark.anyio
    async def test_mixed_priorities_interleaved(self):
        """Mixed priorities interleaved correctly."""
        queue = PriorityTaskQueue()

        await queue.put("normal1", Priority.NORMAL)
        await queue.put("high1", Priority.HIGH)
        await queue.put("low1", Priority.LOW)
        await queue.put("normal2", Priority.NORMAL)
        await queue.put("high2", Priority.HIGH)

        # Should get: high1, high2, normal1, normal2, low1
        assert await queue.get() == "high1"
        assert await queue.get() == "high2"
        assert await queue.get() == "normal1"
        assert await queue.get() == "normal2"
        assert await queue.get() == "low1"

    @pytest.mark.anyio
    async def test_qsize(self):
        """qsize returns current queue size."""
        queue = PriorityTaskQueue()

        assert queue.qsize() == 0

        await queue.put("task1")
        assert queue.qsize() == 1

        await queue.put("task2")
        assert queue.qsize() == 2

        await queue.get()
        assert queue.qsize() == 1

    @pytest.mark.anyio
    async def test_empty(self):
        """empty returns True when queue is empty."""
        queue = PriorityTaskQueue()

        assert queue.empty() is True

        await queue.put("task")
        assert queue.empty() is False

        await queue.get()
        assert queue.empty() is True

    @pytest.mark.anyio
    async def test_task_done_and_join(self):
        """task_done and join work correctly."""
        queue = PriorityTaskQueue()
        results = []

        async def worker():
            task = await queue.get()
            results.append(task)
            queue.task_done()

        await queue.put("work")

        # Process the task
        await worker()

        # Join should complete immediately since task_done was called
        await queue.join()

        assert results == ["work"]

    @pytest.mark.anyio
    async def test_complex_object_tasks(self):
        """Queue handles complex objects as tasks."""
        queue = PriorityTaskQueue()

        task1 = {"id": 1, "data": [1, 2, 3]}
        task2 = {"id": 2, "data": [4, 5, 6]}

        await queue.put(task1, Priority.LOW)
        await queue.put(task2, Priority.HIGH)

        assert await queue.get() == task2
        assert await queue.get() == task1
