import asyncio
import base64
import io

import pytest
from aiohttp import web
from astrbot_plugin_image_generation.adapter.custom_http_adapter import (
    CustomHTTPAdapter,
)
from astrbot_plugin_image_generation.core.adapters.http_transport import (
    ProtocolError,
    bounded_read,
    endpoint_url,
    public_ip,
)
from astrbot_plugin_image_generation.core.adapters.runtime import AttemptRuntime
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    GenerationRequest,
    ImageData,
)
from astrbot_plugin_image_generation.core.tasks.models import GenerationTaskRecord
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore
from PIL import Image


def png():
    buf = io.BytesIO()
    Image.new("RGB", (2, 2)).save(buf, "PNG")
    return buf.getvalue()


def run(mode):
    async def test():
        calls = []
        started = asyncio.Event()

        async def serve(req):
            calls.append(req.path)
            if req.path == "/submit":
                if mode == "multipart":
                    assert (await req.post())["file"].file.read() == png()
                else:
                    body = await req.json()
                    assert body == {"prompt": "cat", "n": 1, "width": 1024}
                if mode == "ambiguous":
                    return web.Response(status=503)
                if mode == "invalid":
                    return web.json_response({"error": "private detail"})
                if mode == "bad_image":
                    return web.Response(body=b"not image", content_type="image/png")
                if mode in ("sync", "multipart"):
                    return web.Response(body=png(), content_type="image/png")
                if mode == "rate" and calls.count("/submit") == 1:
                    return web.Response(status=429, headers={"Retry-After": "0"})
                return web.json_response({"job": {"id": 42}})
            if req.path == "/jobs/42":
                if req.method == "DELETE":
                    return web.json_response({"done": True})
                started.set()
                if mode == "poll_retry" and calls.count(req.path) == 1:
                    return web.Response(status=503)
                state = (
                    1
                    if mode in ("cancel", "local", "timeout")
                    else 3
                    if mode == "failed"
                    else 2
                )
                return web.json_response(
                    {
                        "state": state,
                        "position": 0,
                        "image": "data:image/png;base64,"
                        + base64.b64encode(png()).decode(),
                    }
                )
            if req.path == "/output":
                return web.json_response({"image": "/file"})
            if req.path == "/file":
                if mode == "redirect":
                    raise web.HTTPFound("/unexpected")
                assert req.headers["Authorization"] == "Bearer fixture"
                return web.Response(body=png(), content_type="image/png")
            raise AssertionError(req.path)

        app = web.Application()
        app.router.add_route("*", "/{path:.*}", serve)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        try:
            cfg = {
                "endpoint": "/submit",
                "payload_json": {
                    "prompt": "{prompt}",
                    "n": "{image_count}",
                    "width": "{width}",
                },
                "retry_backoff_ms": 1,
                "image_result_path": "image",
            }
            if mode == "multipart":
                cfg["edit_json"] = {"multipart_field": "file"}
            if mode not in ("sync", "multipart", "invalid", "bad_image"):
                cfg.update(
                    request_mode="async",
                    submit_json={"task_id_path": "job.id"},
                    poll_json={
                        "endpoint": "/jobs/{task_id}",
                        "status_path": "state",
                        "success_states": [2],
                        "running_states": [1],
                        "failure_states": [3],
                        "interval_seconds": 0.1,
                        "position_path": "position",
                    },
                    cancel_json={
                        "enabled": mode == "cancel",
                        "endpoint": "/jobs/{task_id}",
                        "success_path": "done",
                    },
                )
            if mode in ("result", "redirect"):
                cfg.update(
                    result_json={"endpoint": "/output"},
                    download_headers_json={"Authorization": "Bearer {api_key}"},
                )
            if mode == "timeout":
                cfg["task_timeout"] = 0.15
            adapter = CustomHTTPAdapter(
                AdapterConfig(
                    name="provider_a",
                    base_url=f"http://127.0.0.1:{runner.addresses[0][1]}",
                    api_keys=["fixture"],
                    extra=cfg,
                )
            )
            request = GenerationRequest("cat", task_id="local")
            runtime = AttemptRuntime()
            if mode == "resume":
                runtime.remote.update(
                    stage="running", id="42", signature=adapter.signature()
                )
            if mode == "multipart":
                request.images = [ImageData(png(), "image/png")]
            task = asyncio.create_task(adapter.generate(request, runtime=runtime))
            if mode in ("cancel", "local"):
                await asyncio.wait_for(started.wait(), 2)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert runtime.remote["stage"] == (
                    "cancelled" if mode == "cancel" else "local_stopped_remote_unknown"
                )
            else:
                result = await asyncio.wait_for(task, 3)
                if mode in (
                    "failed",
                    "invalid",
                    "bad_image",
                    "ambiguous",
                    "redirect",
                    "timeout",
                ):
                    assert (
                        result.error
                        and result.stop_failover
                        and "private detail" not in result.error
                    )
                else:
                    assert result.images == [png()], result.error
            assert "/unexpected" not in calls
            assert calls.count("/submit") == (
                0 if mode == "resume" else 2 if mode == "rate" else 1
            )
        finally:
            await runner.cleanup()

    asyncio.run(test())


@pytest.mark.parametrize(
    "mode",
    [
        "sync",
        "multipart",
        "result",
        "redirect",
        "inline",
        "invalid",
        "failed",
        "poll_retry",
        "ambiguous",
        "rate",
        "cancel",
        "local",
        "timeout",
        "resume",
        "bad_image",
    ],
)
def test_transport(mode):
    run(mode)


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "::1", "10.0.0.1", "169.254.169.254", "::ffff:127.0.0.1"]
)
def test_restricted(address):
    with pytest.raises(ProtocolError):
        public_ip(address)


def test_endpoint():
    with pytest.raises(ProtocolError):
        endpoint_url("", "https://{prompt}/", {"prompt": "host"})
    assert (
        endpoint_url(
            "https://api.example.com", "/jobs/{task_id}", {"task_id": "a/b?x"}
        ).raw_path
        == "/jobs/a%2Fb%3Fx"
    )


def test_bounded():
    with pytest.raises(ProtocolError):
        asyncio.run(bounded_read(type("Large", (), {"content_length": 100}), 1))


def test_store(tmp_path):
    store = GenerationTaskStore(tmp_path / "tasks.json")
    record = GenerationTaskRecord(
        "local",
        "test",
        "scope",
        "cat",
        0,
        1,
        "",
        "",
        model_locked=True,
        remote_jobs={"1": {"stage": "running", "id": "private", "position": 0}},
    )
    store.save([record])
    restored = store.load()[0]
    assert restored.model_locked and restored.remote_jobs == record.remote_jobs
    assert restored.remote_status() == {"1": {"stage": "running", "position": 0}}
