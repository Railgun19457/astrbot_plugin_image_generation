# 插件间公共 API

通用生图 v2.2.0 通过 AstrBot 4.30.4 的 `image-generation` 服务向其他插件提供异步 API。服务复用审核、任务队列和参考图处理流程。调用方用任务 ID 取回本地图片路径，并决定是否发送图片。

服务返回可序列化的字典，任务时间使用 ISO 8601 字符串。完整签名见[服务契约](../service_protocol.py)。调用方可以将[类型存根](../contract/image-generation/__init__.pyi)放在 `typings/image_generation_contract/__init__.pyi`，用于类型检查和补全。

## 获取 API 实例

```python
from astrbot.api.star import ServiceUnavailableError

try:
    api = await self.context.service.require(
        "railgun19457/astrbot_plugin_image_generation",
        "image-generation",
        timeout=0,
    )
    model_info = await api.list_models(event.unified_msg_origin)
except ServiceUnavailableError:
    model_info = None
```

提供方重载后，旧句柄会失效。每次处理指令或执行后台任务时重新获取句柄，并在获取和调用时处理 `ServiceUnavailableError`。如果生图只是消费插件的可选功能，可以在服务不可用时提示用户，其他功能照常使用。

如果消费插件必须依赖通用生图才能运行，在消费方的 `metadata.yaml` 声明硬依赖，并按已验证的兼容范围选择版本。加载消费插件前，先安装并启用符合该范围的通用生图版本。

```yaml
astrbot_version: ">=4.30.4"
dependencies:
  railgun19457/astrbot_plugin_image_generation: ">=2.2,<3"
```

### 从旧版公共 API 迁移

- 将 `plugin.public_api` 替换为 `self.context.service.require(...)` 获取的服务句柄。
- 给 `get_generation_task()` 和 `cancel_generation_task()` 加上 `await`。将 `result.ok`、`snapshot.result_paths` 等属性访问改为 `result["ok"]`、`snapshot["result_paths"]`。
- 旧版 `reference_image_data` 中的 `ImageData` 或 `(bytes, mime_type)` 元组改传 Base64 字典。见[直接传入图片二进制](#示例直接传入图片二进制)。

## 注意事项

- 任务接口返回任务信息或本地图片路径，模型列表接口返回可选模型标识
- `unified_msg_origin` 可选：
  - 传入时执行会话黑白名单、冷却与群聊/兼容会话额度；同时传入真实 `sender_id` 才能执行个人额度。按实际保存数量结算
  - 不传入时沿用系统调用，不计会话或个人额度；不能携带 `sender_id`
- 提示词审核和图片审核仍按插件配置执行
- `task_id` 由 API 自动生成
- 提交任务会在收集参考图和预约额度前预检查队列容量；队列满时直接返回 `queue_full`
- 任务历史元数据默认会持久化，插件重载后最近的已结束任务仍可查询。开启重载续跑时，符合恢复条件的任务会使用原模型继续执行
- 历史持久化内容包括会话标识、提示词摘要、结果路径和错误摘要，可通过“任务持久化”配置关闭或调整保留条数/天数；未结算额度任务仍保存不含提示词和图片路径的最小恢复记录
- 生成的图片默认持久化到插件数据目录的 `generated_images/`，可通过“持久化生成的图片”和“持久化图片数量上限”控制
- 关闭图片持久化或超出数量上限后，历史任务的 `result_paths` 可能指向已被清理的临时文件，调用方需要自行检查路径是否仍存在
- `requested_count` 是请求的主图数量上限。`result_count` 是实际保存的主图数量。GIF 附带的分镜会出现在结果路径中，单独保存且不计入这两个数量。
- 调用方可直接用字符串比较返回字典的 `code` 字段

## 调用身份与额度

`submit_generation_task` 和 `generate_image_files` 使用同一套身份与额度规则。

| 调用形态 | 任务记录中的身份 | 额度处理 |
| :--- | :--- | :--- |
| UMO + 真实 sender_id | `user` | 群聊额度（或私聊兼容额度）与个人额度按各自开关共同检查、预留和结算。 |
| 仅 UMO，默认 `auto` | `legacy` | 保留旧会话限额及黑白名单/冷却；跳过无法识别的个人额度，不把 UMO 当个人 ID。 |
| 无 UMO、无 sender_id | `system` | 沿用旧系统调用，不计会话/个人额度；仍执行审核与任务队列限制。 |
| 显式 `system` + UMO，无 sender_id | `system` | 计入群聊/兼容会话额度及会话限制；不计个人额度。 |
| 显式 `user` 缺 sender_id，或 sender_id 缺 UMO | 拒绝 | 返回 `rejected`，`error="invalid_identity"`，不会创建任务或预留。 |

显式 `system` 不能携带 sender_id；`legacy` 携带 sender_id 会按 `user` 处理，不能借此绕过个人额度。非法 `caller_type` 会被拒绝。群私聊通过 AstrBot `MessageSession.from_str()` 和标准 `MessageType` 识别；旧的不透明 UMO 保留会话限额，不误称为群聊。

只有个人额度启用而调用方未传 sender_id 时，兼容旧调用仍然可用，个人额度不会生效。公共 API 是受信任的插件间 Python 接口，不能依靠可省略身份参数阻止恶意插件；面向用户的调用方应传真实事件身份，后台系统任务则明确标注 `caller_type="system"`。`is_admin` 也应来自 `event.is_admin()`，不可由用户文本或 LLM 决定。

开启跨会话共享后，个人额度在同一适配器实例内按发送者汇总。群聊调用可同时传入 `group_id=event.get_group_id()`，让群额度使用实际群或频道标识，尤其适用于隔离 UMO。

任务记录持久化调用身份、发送者、两层额度键、提交日期、预留数量和豁免状态。等待超时只结束本次等待，任务继续由后台队列管理并保留额度，最终按实际结果结算。需要结束任务时，另行调用取消接口。

### 任务会话归属

- `get_generation_task()` 和 `wait_generation_result()` 新增可选关键字参数 unified_msg_origin。传入时只返回对应会话任务，不匹配视为不存在；省略时保持原有按 ID 读取的语义。面向用户的命令应保存提交时的 `task_id` 和 UMO，并在查询或返回图片前校验当前会话。
- `cancel_generation_task()` 传入非空 UMO 时，服务会与任务提交时的 UMO 比对。省略 UMO 或传空字符串时，取消仅按任务 ID 匹配。聊天命令应传 `event.unified_msg_origin`。需要限制为任务发起人才能操作时，由调用方校验发送者 ID。

## 接口总览

| 接口 | 返回类型 | 说明 |
| :--- | :--- | :--- |
| `submit_generation_task(...)` | `ImageGenerationSubmitResult` | 提交后台任务，立即返回任务 ID。 |
| `get_generation_task(task_id)` | `ImageGenerationTaskSnapshot \| None` | 查询任务快照。 |
| `cancel_generation_task(task_id, *, unified_msg_origin=None)` | `ImageGenerationOperationResult` | 取消任务。 |
| `wait_generation_result(task_id, *, timeout_seconds=None, poll_interval_seconds=0.5)` | `ImageGenerationResult` | 等待任务结束并返回图片路径。 |
| `generate_image_files(...)` | `ImageGenerationResult` | 提交任务并等待完成的快捷方法。 |
| `list_models(unified_msg_origin=None)` | `ImageGenerationModelList` | 查询可选模型、会话当前模型及全局默认模型。 |

## `list_models(unified_msg_origin=None)`

无需参数即可获取全局模型列表。传入会话 UMO 时，`current_model` 为该会话实际使用的模型。没有会话绑定时使用全局默认值。返回字段如下。

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `model_details` | dict（可选） | 完整模型标识到用途、别名、能力与路由设置的映射，不含鉴权字段。 |
| `available_models` | `list[str]` | 按插件配置排序的 `供应商/模型` 标识，可原样传给 `model` 参数。 |
| `current_model` | `str` | 当前会话生效的模型，未配置时为空字符串。 |
| `global_default_model` | `str` | 全局默认模型，未配置时为空字符串。 |

## `submit_generation_task(...)`

提交后台生图任务，成功后立即返回任务 ID，不等待图片生成完成。

### 签名

```python
async def submit_generation_task(
    *,
    prompt: str = "",
    unified_msg_origin: str | None = None,
    source: str = "公共接口",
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
) -> ImageGenerationSubmitResult
```

### 参数

| 参数 | 说明 |
| :--- | :--- |
| `prompt` | 额外提示词。默认不会从正文匹配模板名称；开启插件“提示词正文匹配”后才会扫描勾选的预设/人设。若 `presets` 或 `personas` 能生成有效提示词，可为空。 |
| `unified_msg_origin` | 可选会话作用域。传入后按该会话检查并扣减额度。 |
| `source` | 任务来源，仅用于日志和任务记录，建议填调用方插件名。 |
| `image_count` | 生成数量；不传使用插件默认值，超过插件配置上限会被截断。 |
| `aspect_ratio` | 宽高比，如 `"1:1"` 或 `"16:9"`。省略时优先采用预设，再使用全局默认。 |
| `resolution` | 分辨率，如 `"1K"`、`"1.5K"`、`"2K"` 或 `"4K"`。省略时优先采用预设，再使用全局默认。 |
| `reference_image_sources` | 参考图来源。支持字符串、列表、嵌套列表、包含 `url`/`path`/`file`/`name` 的字典；可为 HTTP(S) URL、本地路径、`file://` URL 或插件数据目录下 `files/...` 路径。本地路径仅允许当前会话 workspace、AstrBot temp 目录和本插件数据目录，并会校验真实图片类型。 |
| `reference_image_data` | 参考图字典列表。每项含 `data_base64` 和 `mime_type`，可加 `source_url`。`data_base64` 使用不带数据 URL 前缀的标准 Base64。 |
| `presets` | 一个或多个预设名。字符串可用空格分隔多个名称。 |
| `personas` | 一个或多个人设名。字符串可用空格分隔多个名称；人设参考图会在模型支持图生图时自动加入。 |
| `is_admin` | 仅在传入 `unified_msg_origin` 时生效，用于 AstrBot 管理员额度豁免判断，豁免后仍记录用量。 |
| `sender_id` | 可选真实发送者 ID；请直接传 `event.get_sender_id()`。与 UMO 一起用于个人额度，不接受昵称、提示词推断或群 UMO 冒充个人。 |
| `group_id` | 可选实际群或频道 ID，取自 `event.get_group_id()`。用于标准群聊 UMO 的共享群额度。 |
| `caller_type` | 默认 `"auto"`：根据是否提供 UMO / sender_id 区分用户、旧版会话和系统调用。可显式传 `"user"`、`"legacy"`、`"system"`，见下文。 |
| `model` | 该任务要使用的模型，填 `list_models()` 返回的完整 `供应商/模型` 标识或已配置的别名。启用自动选择后可传 `"auto"`。指定模型默认固定渠道，可配置同名跨渠道重试。省略时优先使用模板绑定，再使用会话模型或全局默认模型。 |

### 行为

- 最终提示词按 `presets` → `personas` → `prompt` 顺序拼接。
- 插件默认不扫描 `prompt` 正文中的模板名称；开启“提示词正文匹配”后才会按勾选项补匹配。
- 出图尺寸按显式参数、预设和全局默认值的顺序选取。
- 创建的任务不会主动发送结果，结果路径写入任务快照的 `result_paths`。

### 参考图处理

所选模型支持图生图时，插件会收集参考图，校验图片类型和大小并去重。传入的 Base64 图片解码或校验失败时，返回 `invalid_reference_image`。

所选适配器未启用图生图能力时，插件会跳过 `reference_image_sources`、`reference_image_data` 以及预设、人设中的参考图，仍可提交任务并成功生成图片。任务快照中的 `reference_image_count` 表示入队时实际收集的参考图数量，此时为 `0`。依赖参考图的调用方应选择已配置图生图能力的模型，并通过任务快照检查收集到的参考图数量。`generate_image_files()` 也遵循这套规则，可用返回的 `task_id` 获取快照。

### 返回码

| `code` | `ok` | 说明 |
| :--- | :---: | :--- |
| `accepted` | `True` | 任务已提交。 |
| `generator_not_initialized` | `False` | 生成器未初始化。 |
| `api_key_missing` | `False` | 未配置 API Key。 |
| `model_not_found` | `False` | 指定模型不在可用模型列表中，或在入队前已被移除。 |
| `invalid_reference_image` | `False` | 处理图生图请求时，Base64 参考图的格式、编码、文件类型或大小校验失败。 |
| `template_not_found` | `False` | 指定预设或人设不存在。 |
| `empty_prompt` | `False` | 最终提示词为空。 |
| `rate_limited` | `False` | 命中额度、频率或黑名单限制。 |
| `prompt_blocked` | `False` | 提示词审核未通过。 |
| `queue_full` | `False` | 生图任务队列已满。 |
| `task_manager_closed` | `False` | 任务管理器正在关闭或暂不可用。 |
| `task_id_conflict` | `False` | 自动生成的任务 ID 冲突。 |
| `rejected` | `False` | 任务因其他创建错误被拒绝。 |

### 示例

```python
submit = await api.submit_generation_task(
    prompt="未来城市夜景",
    source="astrbot_plugin_example",
    image_count=2,
    aspect_ratio="16:9",
)

if not submit["ok"]:
    error_message = submit["message"]
    return

task_id = submit["task_id"]
```

## `get_generation_task(task_id)`

查询任务快照。任务不存在时返回 `None`。

### 签名

```python
async def get_generation_task(task_id: str, *, unified_msg_origin: str | None = None) -> ImageGenerationTaskSnapshot | None
```

### 示例

```python
snapshot = await api.get_generation_task(task_id)

if snapshot and snapshot["status"] == "succeeded":
    image_paths = snapshot["result_paths"]
```

## `cancel_generation_task(...)`

取消仍在排队或运行中的任务。

### 签名

```python
async def cancel_generation_task(
    task_id: str,
    *,
    unified_msg_origin: str | None = None,
) -> ImageGenerationOperationResult
```

### 参数

| 参数 | 说明 |
| :--- | :--- |
| `task_id` | 要取消的任务 ID。 |
| `unified_msg_origin` | 可选。非空时只允许取消同一 UMO 下的任务。省略或留空时仅按任务 ID 匹配。 |

### 返回码

| `code` | `ok` | 说明 |
| :--- | :---: | :--- |
| `cancel_requested` | `True` | 已请求取消或任务已取消。 |
| `cancel_failed` | `False` | 任务不存在、已结束或会话不匹配。具体原因看 `message`。 |

### 示例

```python
cancel_result = await api.cancel_generation_task(
    task_id,
    unified_msg_origin=event.unified_msg_origin,
)

if not cancel_result["ok"]:
    error_message = cancel_result["message"]
```

## `wait_generation_result(...)`

等待任务结束，并返回生成图片路径。

### 签名

```python
async def wait_generation_result(
    task_id: str,
    *,
    unified_msg_origin: str | None = None,
    timeout_seconds: float | None = None,
    poll_interval_seconds: float = 0.5,
) -> ImageGenerationResult
```

### 参数

| 参数 | 说明 |
| :--- | :--- |
| `task_id` | 要等待的任务 ID。 |
| `timeout_seconds` | 等待超时时间；`None` 表示不主动超时。 |
| `poll_interval_seconds` | 兼容旧版本保留；当前优先使用任务完成事件等待。 |

`queued`、`running`、`cancelling` 都是等待过程中的中间状态；本接口会继续等待直到任务进入终态、超时或任务不存在。

### 返回码

| `code` | `ok` | 说明 |
| :--- | :---: | :--- |
| `succeeded` | `True` | 任务成功并返回图片路径。 |
| `no_result` | `False` | 任务状态成功，但没有图片路径。 |
| `timeout` | `False` | 等待超时，任务可能仍在后台运行。 |
| `not_found` | `False` | 任务不存在。 |
| `failed` | `False` | 任务失败。 |
| `cancelled` | `False` | 任务已取消。 |

### 示例

```python
result = await api.wait_generation_result(
    task_id,
    timeout_seconds=180,
)

if result["ok"]:
    image_paths = result["paths"]
else:
    error_message = result["message"]
```

## `generate_image_files(...)`

快捷方法：内部先调用 `submit_generation_task()`，提交成功后再调用 `wait_generation_result()`。

### 签名

```python
async def generate_image_files(
    *,
    prompt: str = "",
    unified_msg_origin: str | None = None,
    source: str = "公共接口",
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
    poll_interval_seconds: float = 0.5,
) -> ImageGenerationResult
```

### 参数

除 `timeout_seconds` 和 `poll_interval_seconds` 外，其余生图参数与 `submit_generation_task()` 相同。

| 参数 | 说明 |
| :--- | :--- |
| `timeout_seconds` | 等待任务完成的超时时间；提交失败时不会等待。 |
| `poll_interval_seconds` | 兼容旧版本保留；当前优先使用任务完成事件等待。 |

## 返回码总览

返回字典的 `code` 字段可以与下列字符串比较。

| `code` | 适用接口 | `ok` | 说明 |
| :--- | :--- | :---: | :--- |
| `accepted` | `submit_generation_task` | `True` | 任务已提交。 |
| `generator_not_initialized` | `submit_generation_task`、`generate_image_files` | `False` | 生成器未初始化。 |
| `api_key_missing` | `submit_generation_task`、`generate_image_files` | `False` | 当前适配器需要 API Key，但未配置。 |
| `model_not_found` | `submit_generation_task`、`generate_image_files` | `False` | 指定生图模型不可用。 |
| `invalid_reference_image` | `submit_generation_task`、`generate_image_files` | `False` | 处理图生图请求时，Base64 参考图校验失败。 |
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

### 示例：不计用户额度

```python
result = await api.generate_image_files(
    prompt="一只赛博朋克风格的猫",
    source="astrbot_plugin_example",
    image_count=2,
    aspect_ratio="1:1",
    timeout_seconds=180,
)

if result["ok"]:
    image_paths = result["paths"]
else:
    error_message = result["message"]
```

### 示例：同时执行群聊与个人额度

```python
result = await api.generate_image_files(
    prompt="一张像素风头像",
    unified_msg_origin=event.unified_msg_origin,
    is_admin=event.is_admin(),
    sender_id=event.get_sender_id(),
    group_id=event.get_group_id(),
    caller_type="user",
    source="astrbot_plugin_example",
    timeout_seconds=180,
)
```

### 示例：使用预设、人设和参考图

```python
result = await api.generate_image_files(
    presets=["头像", "二次元"],
    personas="看板娘",
    prompt="蓝色眼睛，微笑",
    reference_image_sources=["files/ref.png"],
    source="astrbot_plugin_example",
    timeout_seconds=180,
)
```

### 示例：直接传入图片二进制

```python
from base64 import b64encode

with open("E:/images/ref.png", "rb") as f:
    ref_data_base64 = b64encode(f.read()).decode("ascii")

result = await api.generate_image_files(
    prompt="改成像素风",
    reference_image_data=[{"data_base64": ref_data_base64, "mime_type": "image/png"}],
    source="astrbot_plugin_example",
    timeout_seconds=180,
)
```

## 返回对象

### `ImageGenerationSubmitResult`

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `ok` | `bool` | 是否提交成功。 |
| `code` | `str` | 机器可读状态码。 |
| `message` | `str` | 人类可读说明。 |
| `task_id` | `str \| None` | 提交成功后的任务 ID。 |
| `error` | `str` | 失败原因；成功时为空字符串。 |

### `ImageGenerationResult`

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `ok` | `bool` | 是否成功获得图片路径。 |
| `code` | `str` | 机器可读状态码。 |
| `message` | `str` | 人类可读说明。 |
| `task_id` | `str` | 任务 ID。提交失败且未创建任务时为空字符串。 |
| `paths` | `list[str]` | 生成图片的本地文件路径列表。 |
| `error` | `str` | 失败原因；成功时为空字符串。 |

### `ImageGenerationOperationResult`

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `ok` | `bool` | 操作是否成功。 |
| `code` | `str` | 机器可读状态码。 |
| `message` | `str` | 人类可读说明。 |
| `task_id` | `str \| None` | 目标任务 ID。 |
| `error` | `str` | 失败原因；成功时为空字符串。 |

### `ImageGenerationTaskSnapshot`

新增可选 model、native_size（实际指定的像素尺寸，未覆盖时为空）及 remote_jobs。后者以子请求序号字符串为键，返回 stage、时间及服务端实际提供的 progress、position、eta；不返回远端 ID。取消接口成功表示本地请求已受理，远端状态以快照为准。

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `task_id` | `str` | 任务 ID。 |
| `status` | `str` | 英文状态：`queued`、`running`、`succeeded`、`failed`、`cancelling`、`cancelled`。 |
| `active` | `bool` | 任务是否仍在进行。 |
| `source` | `str` | 任务来源。 |
| `requested_count` | `int` | 请求图片数量与最大保存数量；部分失败时结果数会减少。 |
| `result_count` | `int` | 实际保存的主图数量。 |
| `reference_image_count` | `int` | 实际参考图数量。 |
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

## 完整任务流程示例

```python
submit = await api.submit_generation_task(
    prompt="未来城市夜景",
    source="astrbot_plugin_example",
    reference_image_sources=["https://example.com/ref.png"],
)

if not submit["ok"] or not submit["task_id"]:
    error_message = submit["message"]
    return

snapshot = await api.get_generation_task(submit["task_id"])

result = await api.wait_generation_result(
    submit["task_id"],
    timeout_seconds=180,
)

if result["ok"]:
    image_paths = result["paths"]
else:
    error_message = result["message"]
```
