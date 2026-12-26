"""Post-generation cleanup, quota settlement and failure notices."""

from __future__ import annotations

from ..tasks.models import (
    GenerationTaskRecord,
    GenerationTaskStatus,
)


class GenerationCompletionMixin:
    def _handle_generation_task_terminal(self, record: GenerationTaskRecord):
        """Handle quota and staged file cleanup when a task reaches terminal state.

        Args:
            record: Terminal generation task record.
        """
        self._cleanup_task_reference_files(record.task_id)
        self.generation_executor.settle_generation_task_quota_once(record.task_id)
        if self.retired_generators_idle():
            self.task_manager.create_task(
                self.generator_pool.close_retired(),
                name="image_generation_release_retired",
            )
        # The queue awaits failure notification before waking tool waiters.
        if record.status == GenerationTaskStatus.FAILED:
            return self.generation_executor.notify_failure(record)
        return None
