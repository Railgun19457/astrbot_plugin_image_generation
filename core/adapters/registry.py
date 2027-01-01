"""Explicit provider registry. Importing it never creates an HTTP client."""

from ..shared.types import AdapterType
from .definition import AdapterDefinition
from .providers.agnes_ai import definition as agnes_ai
from .providers.codex_oauth import definition as codex_oauth
from .providers.codex_responses import definition as codex_responses
from .providers.comfyui import definition as comfyui
from .providers.custom_http import definition as custom_http
from .providers.gemini import definition as gemini
from .providers.gitee_ai import definition as gitee_ai
from .providers.grok import definition as grok
from .providers.modelscope import definition as modelscope
from .providers.novelai import definition as novelai
from .providers.openai import definition as openai
from .providers.openai_chat import definition as openai_chat
from .providers.siliconflow_adapter import definition as siliconflow
from .providers.volcengine_ark import definition as volcengine_ark


def _register(*definitions: AdapterDefinition) -> dict[AdapterType, AdapterDefinition]:
    registry = {}
    for definition in definitions:
        if definition.type in registry:
            raise ValueError(f"Duplicate adapter: {definition.type}")
        # Fail during registration, before a malformed declaration can be served.
        if not definition.schema.get("name"):
            raise ValueError(f"Missing provider name: {definition.type}")
        registry[definition.type] = definition
    if missing := set(AdapterType) - registry.keys():
        raise ValueError(f"Missing adapters: {missing}")
    return registry


REGISTRY = _register(
    gemini,
    openai_chat,
    openai,
    volcengine_ark,
    siliconflow,
    gitee_ai,
    agnes_ai,
    grok,
    modelscope,
    codex_responses,
    codex_oauth,
    comfyui,
    custom_http,
    novelai,
)
