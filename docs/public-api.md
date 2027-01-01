# 插件间公共 API

其他插件通过 AstrBot 的 `image-generation` 服务调用生图。选择接口时，先决定是否需要在等待期间查询进度或取消任务。

- 只需要图片文件，调用 `generate_image_files()`，成功后读取 `result["paths"]`。
- 需要先向用户返回任务 ID，调用 `submit_generation_task()`，再通过原任务 ID [查询、等待或取消](#管理已提交的任务)。
- 两种方式都经过模板、模型路由、审核、额度和任务队列。插件返回本地文件路径，由调用方发送图片。

## 获取 API 实例

下面的例子可以放在消费插件的异步事件处理方法中。`event` 是当前聊天事件，`self.context` 是 AstrBot 上下文。

```python
from astrbot.api.star import ServiceUnavailableError

try:
    api = await self.context.service.require(
        "railgun19457/astrbot_plugin_image_generation",
        "image-generation",
        timeout=0,
    )
    result = await api.generate_image_files(
        prompt="雨后的小镇，水彩插画",
        unified_msg_origin=event.unified_msg_origin,
        sender_id=event.get_sender_id(),
        group_id=event.get_group_id(),
        is_admin=event.is_admin(),
        caller_type="user",
        source="astrbot_plugin_example",
        timeout_seconds=180,
    )
except ServiceUnavailableError:
    yield event.plain_result("生图服务暂不可用")
    return

if not result["ok"]:
    yield event.plain_result(result["message"])
    return

for path in result["paths"]:
    yield event.image_result(path)
```

服务重载后请重新获取句柄。若已拿到任务 ID，请先查询原任务，避免重复生成。图片可能被保留策略清理，需要长期保留时请及时复制。

如果消费插件必须依赖通用生图才能运行，在消费方的 `metadata.yaml` 声明硬依赖，并按已验证的兼容范围选择版本。加载消费插件前，先安装并启用符合该范围的通用生图版本。

```yaml
astrbot_version: ">=4.30.4"
dependencies:
  railgun19457/astrbot_plugin_image_generation: ">=2.4,<3"
```

## 接口总览

| 接口 | 返回类型 | 说明 |
| :--- | :--- | :--- |
| `submit_generation_task(...)` | `ImageGenerationSubmitResult` | 提交后台任务，立即返回任务 ID。 |
| `get_generation_task(task_id, *, unified_msg_origin=None)` | `ImageGenerationTaskSnapshot \| None` | 查询任务快照。 |
| `cancel_generation_task(task_id, *, unified_msg_origin=None)` | `ImageGenerationOperationResult` | 取消任务。 |
| `wait_generation_result(task_id, *, unified_msg_origin=None, timeout_seconds=None)` | `ImageGenerationResult` | 等待任务结束并返回图片路径。 |
| `generate_image_files(...)` | `ImageGenerationResult` | 提交任务并等待完成的快捷方法。 |
| `list_models(unified_msg_origin=None)` | `ImageGenerationModelList` | 查询可选模型、会话当前模型及全局默认模型。 |

服务返回可序列化的字典，任务时间使用 ISO 8601 字符串。完整签名见[服务契约](../service_protocol.py)。调用方可以将[类型存根](../contract/image-generation/__init__.pyi)放在 `typings/image_generation_contract/__init__.pyi`，用于类型检查和补全。

## 调用身份与额度

`submit_generation_task` 和 `generate_image_files` 使用同一套身份与额度规则。

| 调用形态 | 任务记录中的身份 | 额度处理 |
| :--- | :--- | :--- |
| UMO + 真实 sender_id | `user` | 群聊额度（或私聊兼容额度）与个人额度按各自开关共同检查、预留和结算。 |
| 仅 UMO，默认 `auto` | 拒绝 | 请传真实发送者，后台任务可显式指定 `system`。 |
| 无 UMO、无 sender_id | `system` | 不计会话/个人额度；仍执行审核与任务队列限制。 |
| 显式 `system` + UMO，无 sender_id | `system` | 计入群聊/兼容会话额度及会话限制；不计个人额度。 |
| 显式 `user` 缺 sender_id，或 sender_id 缺 UMO | 拒绝 | 返回 `rejected`，`error="invalid_identity"`，不会创建任务或预留。 |

用户调用从事件读取 `sender_id`、`group_id` 和 `is_admin`。群聊开启隔离对话时，传入实际群 ID 可以让同群请求共用群额度。显式 `system` 不能携带发送者 ID。

### 任务会话归属

聊天命令查询、等待或取消任务时，请始终传入提交时的 `unified_msg_origin`。省略会话作用域时，服务仅按任务 ID 查找。若只允许发起人操作，调用方还需检查发送者 ID。

## `list_models(unified_msg_origin=None)`

```python
info = await api.list_models(event.unified_msg_origin)
choices = info["available_models"]
details = info.get("model_details", {})
for key in choices:
    label = details.get(key, {}).get("display_name") or key
    print(key, label)
```

无需参数即可获取全局模型列表。传入会话 UMO 时，`current_model` 为该会话实际使用的模型。没有会话绑定时使用全局默认值。返回字段如下。

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `model_details` | dict（可选） | 以渠道和路由标识为键。渠道条目包含逻辑 ID、别名和能力，路由条目提供类型和显示名。逻辑 ID 不一定是此字典的键。 |
| `available_models` | `list[str]` | 可选路由、逻辑模型和精确渠道的标识列表。可以直接传给 `model`。 |
| `current_model` | `str` | 当前会话生效的模型，未配置时为空字符串。 |
| `global_default_model` | `str` | 全局默认模型，未配置时为空字符串。 |

若希望沿用模板和会话的选择，省略 `model`。将 `current_model` 原样传回可能把原先的逻辑选择固定到具体渠道。自动路由在请求到来后才选出实际渠道。

## 生图参数

| 参数 | 说明 |
| :--- | :--- |
| `negative_prompt` | 省略或传 `None` 继承默认值，传 `""` 清除。非空文本要求渠道支持负面提示词。 |
| `parameters` | 高级参数字典，例如 `{"steps": 24, "cfg_scale": 6}`。只接受渠道允许覆盖的字段，显式传入的 `0` 和 `False` 会保留。 |
| `pixels` | 精确尺寸，例如 `"1216x832"`。与宽高比和分辨率互斥，需符合渠道尺寸限制。 |
| `strict_edit` | 传 `True` 要求使用支持编辑的渠道，并提供底图。 |
| `gif_requested` | 默认 `False`。传 `True` 请求动图，需所选渠道支持。 |
| `prompt` | 额外提示词。正文按原文处理。若 `presets` 或 `personas` 能生成有效提示词，可为空。 |
| `unified_msg_origin` | 用户请求必填会话标识。系统请求可省略，详见身份规则。 |
| `source` | 来源标记，建议填写调用方插件名。普通服务请求在路由中归类为 API。 |
| `image_count` | 生成数量；不传使用插件默认值，超过插件配置上限会被截断。 |
| `aspect_ratio` | 宽高比，如 `"1:1"` 或 `"16:9"`。省略时优先采用预设，再使用全局默认。 |
| `resolution` | 分辨率，如 `"1K"`、`"1.5K"`、`"2K"` 或 `"4K"`。省略时优先采用预设，再使用全局默认。 |
| `reference_image_sources` | 参考图来源。支持字符串、列表、嵌套列表、包含 `url`/`path`/`file`/`name` 的字典；可为 HTTP(S) URL、本地路径、`file://` URL 或插件数据目录下 `files/...` 路径。本地路径仅允许当前会话 workspace、AstrBot temp 目录和本插件数据目录，并会校验真实图片类型。 |
| `reference_image_data` | 参考图字典列表。每项含 `data_base64` 和 `mime_type`，可加 `source_url`。`data_base64` 使用不带数据 URL 前缀的标准 Base64。 |
| `presets` | 一个或多个预设名。字符串可用空格分隔多个名称。 |
| `personas` | 一个或多个人设名。字符串可用空格分隔多个名称；人设参考图会在模型支持图生图时自动加入。 |
| `is_admin` | 仅在传入 `unified_msg_origin` 时生效，用于 AstrBot 管理员额度豁免判断，豁免后仍记录用量。 |
| `sender_id` | 用户请求必填真实发送者 ID，请直接传 `event.get_sender_id()`。与 UMO 一起用于个人额度，不接受昵称、提示词推断或群 UMO 冒充个人。 |
| `group_id` | 可选实际群或频道 ID，取自 `event.get_group_id()`。用于标准群聊 UMO 的共享群额度。 |
| `caller_type` | 支持 auto、user 和 system。auto 在传入会话或发送者时按用户校验，否则按系统调用。 |
| `model` | 传逻辑 ID 可在同模型内切换，传 `供应商/模型` 固定渠道。`auto` 使用默认路由，`@route/ID` 指定路由。省略时按模板、会话、全局顺序选择。 |

`submit_generation_task` 和 `generate_image_files` 共用这些参数，后者还接受 `timeout_seconds`。`prompt` 只填写正文。选择模板和请求动图时使用独立参数，不要把聊天命令里的参数块写进提示词。

### 示例：使用预设、人设和参考图

以下调用沿用上面获取的 `api`。请把模板名称换成已保存的名称。模板名含空格时，使用列表能保留完整名称。

```python
result = await api.generate_image_files(
    prompt="站在书店门口",
    presets=["透明水彩"],
    personas=["Alice Blue"],
    reference_image_sources=["files/ref.png"],
    unified_msg_origin=event.unified_msg_origin,
    sender_id=event.get_sender_id(),
    group_id=event.get_group_id(),
    caller_type="user",
    timeout_seconds=180,
)
```

若所选模型不支持传入的参考图，或图片读取、解码、类型或大小校验失败，请处理 `invalid_reference_image`。还要检查模板自带的图片是否占用了渠道的参考图名额。

### 示例：直接传入图片二进制

后台系统任务可先读取自己管理的文件，编码后传给服务。用户请求请沿用上例中的真实身份。

```python
from base64 import b64encode

with open("ref.png", "rb") as f:
    ref_data_base64 = b64encode(f.read()).decode("ascii")

result = await api.generate_image_files(
    prompt="改成像素风",
    caller_type="system",
    reference_image_data=[{"data_base64": ref_data_base64, "mime_type": "image/png"}],
    source="astrbot_plugin_example",
    timeout_seconds=180,
)
```

## 管理已提交的任务

`accepted` 表示任务进入队列。把返回的 `task_id` 和提交时的会话、发送者一同保存，后续操作使用原 ID。

```python
scope = event.unified_msg_origin
snapshot = await api.get_generation_task(task_id, unified_msg_origin=scope)
if snapshot is None:
    yield event.plain_result("当前会话找不到这项任务")
    return

result = await api.wait_generation_result(
    task_id, unified_msg_origin=scope, timeout_seconds=30,
)
if result["code"] == "timeout":
    yield event.plain_result(f"本次等待已超时，可稍后查询任务 {task_id}")
```

等待超时仅结束本次等待。需要停止时，校验调用者有权操作该任务，再执行取消。

```python
operation = await api.cancel_generation_task(
    task_id, unified_msg_origin=event.unified_msg_origin,
)
yield event.plain_result(operation["message"])
```

取消请求被接受后，仍需查询任务终态。上游是否支持远端取消由适配器决定。`queued`、`running` 和 `cancelling` 都是中间状态。

## 返回对象

提交、取消和结果接口都返回 `ok`、`code`、`message`、`error` 和 `task_id`。先判断 `ok`，用 `code` 做程序分支。提交失败时可能没有任务 ID。生成和等待接口另外返回 `paths`，任务快照使用 `result_paths`。

### `ImageGenerationTaskSnapshot`

可选字段 `model` 记录任务首选渠道，回退后仍保留原值。`native_size` 与 `effective_parameters` 取自同一请求，表示向渠道指定的像素尺寸，未指定时为空字符串。`remote_jobs` 按子请求序号字符串索引，包含阶段、时间及上游可提供的 `progress`、`position`、`eta`。调用方不需要远端任务 ID。

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `task_id` | `str` | 任务 ID。 |
| `status` | `str` | 英文状态：`queued`、`running`、`succeeded`、`failed`、`cancelling`、`cancelled`。 |
| `active` | `bool` | 任务是否仍在进行。 |
| `source` | `str` | 任务来源。 |
| `requested_count` | `int` | 请求图片数量与最大保存数量；部分失败时结果数会减少。 |
| `result_count` | `int` | 实际保存的主图数量。 |
| `reference_image_count` | `int` | 实际参考图数量。 |
| `negative_prompt`、`parameters` | `str 或 None`、`dict` | 请求中的负面提示词和高级参数。 |
| `effective_negative_prompt`、`effective_parameters` | `str 或 None`、`dict` | 按图片序号取首个成功请求的实际参数，包含回退渠道默认值。尚无成功记录时返回首选渠道快照。 |
| `aspect_ratio` | `str` | 任务记录中的宽高比参数。 |
| `resolution` | `str` | 任务记录中的分辨率参数。 |
| `result_paths` | `list[str]` | 生成结果的文件路径，可包含 GIF 分镜。 |
| `error` | `str` | 失败原因。 |
| `message` | `str` | 当前任务说明。 |
| `created_at` | `str` | ISO 8601 格式的创建时间。 |
| `started_at` | `str \| None` | ISO 8601 格式的开始时间。 |
| `finished_at` | `str \| None` | ISO 8601 格式的结束时间。 |
| `duration_seconds` | `float \| None` | 运行耗时；未开始时为 `None`。 |
| `request_stats` | `dict[str, int]` | 子请求统计，包含 `total`、`finished`、`succeeded`、`failed`、`cancelled`、`running`、`pending`、`result_count`。 |
| `items` | `list[dict]` | 子请求列表，每项包含 `index`、`status`、`result_count`、`error`、`retry_attempts`、`max_retry_attempts`。 |
| `finished_request_count` | `int` | 已结束子请求数量。 |
| `running_request_count` | `int` | 运行中子请求数量。 |
| `pending_request_count` | `int` | 等待中子请求数量。 |
| `failed_request_count` | `int` | 失败子请求数量。 |
| `cancelled_request_count` | `int` | 已取消子请求数量。 |

## 返回码总览

返回字典的 `code` 字段可以与下列字符串比较。

| `code` | 适用接口 | `ok` | 说明 |
| :--- | :--- | :---: | :--- |
| `accepted` | `submit_generation_task` | `True` | 任务已提交。 |
| `generator_not_initialized` | `submit_generation_task`、`generate_image_files` | `False` | 生成器未初始化。 |
| `api_key_missing` | `submit_generation_task`、`generate_image_files` | `False` | 当前适配器需要 API Key，但未配置。 |
| `model_not_found` | `submit_generation_task`、`generate_image_files` | `False` | 指定生图模型不可用。 |
| `invalid_reference_image` | `submit_generation_task`、`generate_image_files` | `False` | 模型无法接收参考图或参考图处理失败。 |
| `template_not_found` | `submit_generation_task`、`generate_image_files` | `False` | 指定预设或人设不存在。 |
| `empty_prompt` | `submit_generation_task`、`generate_image_files` | `False` | 拼接预设、人设和额外提示词后仍为空。 |
| `rate_limited` | `submit_generation_task`、`generate_image_files` | `False` | 命中黑名单、频率限制或每日额度限制。 |
| `prompt_blocked` | `submit_generation_task`、`generate_image_files` | `False` | 提示词审核未通过。 |
| `queue_full` | `submit_generation_task`、`generate_image_files` | `False` | 生图任务队列已满，任务没有创建。 |
| `task_manager_closed` | `submit_generation_task`、`generate_image_files` | `False` | 任务管理器正在关闭或暂不可用，任务没有创建。 |
| `task_id_conflict` | `submit_generation_task`、`generate_image_files` | `False` | 自动生成的任务 ID 冲突，任务没有创建。 |
| `rejected` | `submit_generation_task`、`generate_image_files` | `False` | 任务因其他创建错误被拒绝。 |
| `cancel_requested` | `cancel_generation_task` | `True` | 已请求取消任务，或任务已处于取消状态。 |
| `cancel_failed` | `cancel_generation_task` | `False` | 任务不存在、任务已结束或会话作用域不匹配。 |
| `not_found` | `wait_generation_result`、`generate_image_files` | `False` | 任务不存在或已被清理。 |
| `timeout` | `wait_generation_result`、`generate_image_files` | `False` | 等待任务完成超时。 |
| `succeeded` | `wait_generation_result`、`generate_image_files` | `True` | 任务成功并返回图片路径。 |
| `no_result` | `wait_generation_result`、`generate_image_files` | `False` | 任务成功结束但没有图片路径。 |
| `failed` | `wait_generation_result`、`generate_image_files` | `False` | 任务失败。 |
| `cancelled` | `wait_generation_result`、`generate_image_files` | `False` | 任务已取消。 |

## 完整任务流程示例

以下函数在消费插件中处理用户请求。把返回的任务 ID 与会话、发送者一起保存，后续查询和取消时沿用原作用域。等待超时仍返回任务 ID，调用方可以稍后继续查询。

```python
from astrbot.api.star import ServiceUnavailableError


async def draw_for_user(self, event, prompt):
    scope = event.unified_msg_origin
    task_id = None
    try:
        api = await self.context.service.require(
            "railgun19457/astrbot_plugin_image_generation",
            "image-generation",
            timeout=0,
        )
        submitted = await api.submit_generation_task(
            prompt=prompt,
            unified_msg_origin=scope,
            sender_id=event.get_sender_id(),
            group_id=event.get_group_id(),
            is_admin=event.is_admin(),
            caller_type="user",
            source="astrbot_plugin_example",
        )
        if not submitted["ok"]:
            return None, [], submitted["message"]

        task_id = submitted["task_id"]
        result = await api.wait_generation_result(
            task_id, unified_msg_origin=scope, timeout_seconds=180,
        )
        if not result["ok"]:
            return task_id, [], result["message"]
        return task_id, result["paths"], result["message"]
    except ServiceUnavailableError:
        return task_id, [], "生图服务暂不可用，请先核对已有任务"
```
