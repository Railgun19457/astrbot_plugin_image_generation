"""Temporary reference media for recoverable generation tasks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config.manager import ConfigManager
    from ..generation.image_processor import ImageProcessor
    from ..tasks.manager import TaskManager


import shutil
from pathlib import Path

from astrbot.api import logger

from ..generation.image_processor import (
    GENERATED_IMAGE_EXTENSIONS,
    ensure_image_dir,
)
from ..references.collector import (
    ensure_image_data,
)
from ..shared.logging import (
    log_prefix,
    safe_log_text,
)
from ..shared.types import ImageData


@dataclass
class ReferenceStaging:
    config_manager: ConfigManager
    image_processor: ImageProcessor
    task_manager: TaskManager
    pending_task_refs_dir: Path

    def stage(
        self,
        task_id: str,
        images_data: list[ImageData | tuple[bytes, str]] | None,
    ) -> list[str]:
        """Persist task reference images so a reload can resume image-to-image tasks."""
        if not images_data or not self.config_manager.generation.resume_tasks_on_reload:
            return []
        target_dir = ensure_image_dir(self.pending_task_refs_dir / task_id)
        staged_paths: list[str] = []
        for idx, raw_image in enumerate(images_data):
            image = ensure_image_data(raw_image)
            suffix = GENERATED_IMAGE_EXTENSIONS.get(image.mime_type, ".png")
            file_path = target_dir / f"ref_{idx}{suffix}"
            try:
                file_path.write_bytes(image.data)
                staged_paths.append(str(file_path))
            except OSError as exc:
                logger.warning(
                    f"{log_prefix('Task', task_id)} 暂存参考图失败: {safe_log_text(exc, 160)}"
                )
                raise
        return staged_paths

    def load(self, paths: list[str]) -> list[ImageData]:
        """Load staged reference images back from disk for a resumed task."""
        images: list[ImageData] = []
        for raw_path in paths:
            file_path = Path(raw_path)
            if not file_path.is_file():
                continue
            try:
                data = file_path.read_bytes()
            except OSError:
                continue
            validated = self.image_processor.validate_image_data(
                data,
                log_source=file_path.name,
            )
            if validated:
                images.append(validated)
        return images

    def cleanup(self, task_id: str) -> None:
        """Remove staged reference images once a task reaches terminal state."""
        target_dir = self.pending_task_refs_dir / task_id
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)

    def cleanup_orphans(self) -> None:
        """Remove stale reference directories belonging to inactive tasks."""
        if not self.pending_task_refs_dir.is_dir():
            return
        active_ids = {
            record.task_id
            for record in self.task_manager.list_generation_tasks(
                include_finished=False,
                limit=500,
            )
        }
        for child in self.pending_task_refs_dir.iterdir():
            if child.is_dir() and child.name not in active_ids:
                shutil.rmtree(child, ignore_errors=True)
