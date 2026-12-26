"""Post-generation cleanup, quota settlement and failure notices."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..adapters.generator import ImageGeneratorPool
    from ..generation.executor import GenerationExecutor
    from ..generation.staging import ReferenceStaging
    from ..tasks.manager import TaskManager


from ..tasks.models import (
    GenerationTask,
    GenerationTaskStatus,
)


@dataclass
class GenerationCompletion:
    staging: ReferenceStaging
    task_manager: TaskManager
    generation_executor: GenerationExecutor
    generator_pool: ImageGeneratorPool

    def retired_generators_idle(self):
        return (
            self.generator_pool.has_retired
            and not self.task_manager.list_generation_tasks(
                include_finished=False, limit=1
            )
        )

    def on_terminal(self, record: GenerationTask):
        """Handle quota and staged file cleanup when a task reaches terminal state.

        Args:
            record: Terminal generation task record.
        """
        record.runtime.fallback_channels = None
        self.staging.cleanup(record.task_id)
        self.generation_executor.settle_generation_task_quota_once(record.task_id)
        if self.retired_generators_idle():
            self.task_manager.create_task(
                self.generator_pool.close_retired(),
                name="image_generation_release_retired",
            )
        # The queue awaits failure notification before waking tool waiters.
        if record.status == GenerationTaskStatus.FAILED:
            return self.generation_executor.sender.notify_failure(record)
        return None
