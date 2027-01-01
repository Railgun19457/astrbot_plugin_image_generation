"""AstrBot service contract for the image generation plugin."""

from typing import NotRequired, Protocol, TypedDict

from astrbot.api.star import service_contract

DEFAULT_SOURCE = "公共接口"

type ReferenceImageSource = (
    str | list[ReferenceImageSource] | dict[str, ReferenceImageSource]
)


class ReferenceImageData(TypedDict):
    """Reference image bytes encoded as standard Base64 without a data-URL prefix."""

    data_base64: str
    mime_type: str
    source_url: NotRequired[str]


class _ImageGenerationResponse(TypedDict):
    ok: bool
    code: str
    message: str
    error: str


class ImageGenerationSubmitResult(_ImageGenerationResponse):
    """Task submission result with a task ID when accepted."""

    task_id: str | None


class ImageGenerationOperationResult(ImageGenerationSubmitResult):
    """Outcome of a task operation such as a cancellation request."""


class ImageGenerationResult(_ImageGenerationResponse):
    """Completed generation or wait result with local image paths."""

    task_id: str
    paths: list[str]


class ImageGenerationTaskItem(TypedDict):
    """Progress and retry details for one image request in a task."""

    index: int
    status: str
    result_count: int
    error: str
    retry_attempts: int
    max_retry_attempts: int


class ImageGenerationTaskSnapshot(TypedDict):
    """Snapshot of one task with timestamps encoded as ISO 8601 strings."""

    remote_jobs: NotRequired[dict[str, dict[str, object]]]
    native_size: NotRequired[str]
    negative_prompt: NotRequired[str | None]
    parameters: NotRequired[dict]
    effective_negative_prompt: NotRequired[str | None]
    effective_parameters: NotRequired[dict]
    model: NotRequired[str]
    task_id: str
    status: str
    active: bool
    source: str
    requested_count: int
    result_count: int
    reference_image_count: int
    aspect_ratio: str
    resolution: str
    result_paths: list[str]
    error: str
    message: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    duration_seconds: float | None
    request_stats: dict[str, int]
    items: list[ImageGenerationTaskItem]
    finished_request_count: int
    running_request_count: int
    pending_request_count: int
    failed_request_count: int
    cancelled_request_count: int


class ImageGenerationModelList(TypedDict):
    """Configured model keys and the effective session and global default keys."""

    model_details: NotRequired[dict[str, dict[str, object]]]
    available_models: list[str]
    current_model: str
    global_default_model: str


@service_contract("image-generation")
class ImageGenerationService(Protocol):
    """Run background image tasks and retrieve local image files in AstrBot."""

    async def submit_generation_task(
        self,
        *,
        prompt: str = "",
        pixels: str = "",
        strict_edit: bool = False,
        negative_prompt: str | None = None,
        parameters: dict | None = None,
        gif_requested: bool = False,
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: ReferenceImageSource | None = None,
        reference_image_data: list[ReferenceImageData] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
    ) -> ImageGenerationSubmitResult:
        """Submit a background task and return once it is accepted or rejected.

        Args:
            prompt: Extra prompt text appended to selected presets and personas.
            unified_msg_origin: Session UMO for model selection, limits and auditing.
            source: Caller label for the task history and logs.
            image_count: Requested number of images, bounded by plugin settings.
            aspect_ratio: Optional width-to-height ratio for this request.
            resolution: Optional output resolution for this request.
            reference_image_sources: URLs or allowed local paths, optionally nested
                in lists or objects with url, path, file or name fields.
            reference_image_data: Base64 reference images with MIME types.
            presets: Preset names as a list or a space-separated string.
            personas: Persona names as a list or a space-separated string.
            is_admin: Quota exemption input derived from the actual event's admin status.
            sender_id: Actual sender ID for per-user quota accounting.
            group_id: Actual group or channel ID for group quota accounting.
            caller_type: Quota identity mode, one of auto, user or system.
            model: Optional provider/model key returned by list_models.

        Returns:
            Submission status and a task ID when accepted. The task stores files
            locally for the caller to use.
        """
        ...

    async def get_generation_task(
        self, task_id: str, *, unified_msg_origin: str | None = None
    ) -> ImageGenerationTaskSnapshot | None:
        """Read a task snapshot by ID. Return None when it is absent or expired."""
        ...

    async def cancel_generation_task(
        self, task_id: str, *, unified_msg_origin: str | None = None
    ) -> ImageGenerationOperationResult:
        """Request cancellation by task ID, scoped to the supplied UMO when present.

        The result reports whether cancellation was requested or is in progress.
        """
        ...

    async def wait_generation_result(
        self,
        task_id: str,
        *,
        unified_msg_origin: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ImageGenerationResult:
        """Wait for a task by ID and return its saved local image paths.

        timeout_seconds ends the wait while the task continues in the background.
        """
        ...

    async def generate_image_files(
        self,
        *,
        prompt: str = "",
        pixels: str = "",
        strict_edit: bool = False,
        negative_prompt: str | None = None,
        parameters: dict | None = None,
        gif_requested: bool = False,
        unified_msg_origin: str | None = None,
        source: str = DEFAULT_SOURCE,
        image_count: int | None = None,
        aspect_ratio: str | None = None,
        resolution: str | None = None,
        reference_image_sources: ReferenceImageSource | None = None,
        reference_image_data: list[ReferenceImageData] | None = None,
        presets: str | list[str] | None = None,
        personas: str | list[str] | None = None,
        is_admin: bool = False,
        sender_id: str | None = None,
        group_id: str | None = None,
        caller_type: str = "auto",
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> ImageGenerationResult:
        """Submit a task with the same inputs as submit_generation_task and wait.

        The wait uses timeout_seconds and returns local paths. An expired wait
        leaves the task running.
        """
        ...

    async def list_models(
        self, unified_msg_origin: str | None = None
    ) -> ImageGenerationModelList:
        """Return configured models for use with the model parameter.

        Pass a session UMO to resolve its current model. Without a UMO,
        current_model is the global default. Unconfigured model keys are empty strings.
        """
        ...
