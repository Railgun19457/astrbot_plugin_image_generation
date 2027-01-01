# 自定义 HTTP 接口配置

上游能用一组固定的 HTTP 请求完成生图时，选择 `custom_http`。先拿到一份成功请求和对应响应，确认接口返回的是图片、图片地址还是任务 ID。需要动态签名、专用流式解析或复杂协议时，优先考虑[专用适配器](../README.md#适配器)。

| 上游响应 | 配置方法 |
| --- | --- |
| 同步返回 JSON | 填写图片结果路径，提取 Base64、data URL 或图片链接 |
| 同步返回 `image/*` | 使用直接返回的图片二进制内容 |
| 返回任务 ID | 选择异步模式，设置提交、轮询、结果获取和可选的取消阶段 |
| 编辑时需要上传文件 | 在带图请求中设置 multipart 文件字段，或按接口要求写入 JSON 数组 |

## 快速配置

1. 进入「通用生图控制台 → 配置 → 图像供应商」，选择「自定义 HTTP 接口」。填入可信的服务地址、请求路径、凭据和上游模型 ID。
2. 先接通无图的最小请求。把认证写到请求头，密钥通过 `{api_key}` 引用。把模型 ID 和提示词分别映射到 `{model}` 和 `{prompt}`。
3. 对照真实响应设置成功状态码、图片结果路径和错误路径。异步接口先看[分阶段示例](#自定义异步任务)。
4. 点击「保存配置」。用 `/生图模型` 找到指定供应商的序号，在测试会话选中后只生成一张图片。验证成功后再启用多图、编辑、尺寸和回退。
5. 用 `/生图模型 重置` 解除测试绑定。若多个渠道共用同一模型，在「模型管理」检查各渠道实际能力。

## URL 构造规则

`custom_http` 使用 `API Base URL` 和 `Endpoint` 构造请求地址：

- 如果 `Endpoint` 是完整 `http://` 或 `https://` 地址，则直接使用 `Endpoint`。
- 否则使用 `API Base URL + Endpoint`。
- 自定义 HTTP 不会自动移除 `API Base URL` 中的 `/v1` 路径。

示例：

| API Base URL | Endpoint | 实际请求地址 |
| :--- | :--- | :--- |
| `https://api.example.com` | `/v1/images/generations` | `https://api.example.com/v1/images/generations` |
| `https://api.example.com/v1` | `/images/generations` | `https://api.example.com/v1/images/generations` |
| 留空 | `https://api.example.com/v1/images` | `https://api.example.com/v1/images` |

## 配置项说明

| 配置项 | 说明 |
| :--- | :--- |
| `供应商名称` | 模型选择前缀，最终格式为 `供应商名称/模型名称`。 |
| `API Base URL` | 接口基础地址。可包含 `/v1` 等路径。 |
| `Endpoint` | 接口路径或完整 URL。支持占位符。 |
| `请求方法` | 支持 `GET`、`POST`、`PUT`、`PATCH`、`DELETE`；推荐 `POST`。 |
| `代理地址` | 可选 HTTP 代理，例如 `http://127.0.0.1:7890`。 |
| `API 密钥` | 可选；模板中用 `{api_key}` 引用。一次任务固定使用同一凭据。 |
| `可用模型列表` | `/生图模型` 中展示的模型列表；模板中用 `{model}` 引用。 |
| `模型能力` | 按接口实际能力勾选文生图、图生图、宽高比、分辨率。 |
| `请求头 JSON` | JSON 对象，作为 HTTP Header。 |
| `查询参数 JSON` | JSON 对象，作为 URL query params。 |
| `请求体 JSON` | JSON 对象，作为 JSON payload。`GET` 和 `DELETE` 不发送请求体。 |
| `图片结果路径` | 从 JSON 响应中提取图片数据的路径。多个路径可用换行或逗号分隔。 |
| `图片结果类型` | `auto`、`base64`、`data_url`、`url`。推荐使用 `auto`。 |
| `错误信息路径` | 从 JSON 响应中提取错误信息的路径。留空时尝试 `error.message` 和 `error`。 |
| `成功 HTTP 状态码` | 响应状态码在列表中时才会继续解析响应。默认 `[200]`。 |

## 占位符

请求头、查询参数、请求体和 Endpoint 都支持占位符。

| 占位符 | 含义 |
| :--- | :--- |
| `{prompt}` | 最终提示词。 |
| `{width}`、`{height}`、`{size}` | 计算得到的宽、高和像素尺寸。未指定尺寸时按 1K 正方形计算。 |
| `{gif_requested}` | 本次是否请求 GIF。 |
| `{model}` | 当前模型名称。 |
| `{api_key}` | 当前使用的 API Key。 |
| `{aspect_ratio}` | 宽高比；未指定时为空字符串。 |
| `{resolution}` | 分辨率；未指定时为空字符串。 |
| `{task_id}` | 当前任务 ID。 |
| `{batch_index}` | 当前子请求序号。 |
| `{batch_count}` | 当前任务总子请求数。 |
| `{requested_count}` | 请求生成数量，同 `{batch_count}`。 |
| `{image_count}` / `{count}` | 当前单次接口请求出图数，固定为 `1`。 |
| `{reference_image_count}` | 参考图数量。 |
| `{reference_images}` | 参考图 data URL 数组。 |
| `{reference_images_data_url}` | 参考图 data URL 数组。 |
| `{reference_images_data_url_nullable}` | 参考图 data URL 数组，可空。 |
| `{reference_images_base64}` | 参考图纯 base64 数组。 |
| `{reference_images_base64_nullable}` | 参考图纯 base64 数组，可空。 |
| `{reference_images_mime_types}` | 参考图 MIME 类型数组。 |
| `{reference_image_0}` | 第一张参考图 data URL。 |
| `{reference_image_0_data_url}` | 第一张参考图 data URL。 |
| `{reference_image_0_base64}` | 第一张参考图纯 base64。 |
| `{reference_image_0_mime_type}` | 第一张参考图 MIME 类型。 |

### 占位符类型规则

如果 JSON 字段值**完全等于**某个占位符，且该占位符对应数组或数字，会按原类型写入：

```json
{
  "images": "{reference_images_data_url}",
  "n": "{image_count}"
}
```

渲染后等价于：

```json
{
  "images": ["data:image/png;base64,..."],
  "n": 1
}
```

**注意**：在此情形下，表中以`_nullable`结尾的两个占位符，当原数组为空数组时渲染后json中将不带此项，否则与本身值相同：

```json
{
  "images": "{reference_images_base64_nullable}",
  "prompt": "{prompt}"
}
```

当没有参考图时，将被渲染为：

```json
{
  "prompt": "Draw a cat."
}
```

如果占位符只是字符串的一部分，则仍然会按字符串替换：

```json
{
  "prompt": "Generate an image: {prompt}"
}
```

## 响应图片提取路径

`图片结果路径` 支持轻量点号路径语法：

- `data.0.b64_json`：取 `data` 数组第 1 项的 `b64_json`
- `data.*.b64_json`：取 `data` 数组每一项的 `b64_json`
- `data.*.url`：取 `data` 数组每一项的 `url`
- `$`：使用整个响应作为图片数据

支持的图片值：

- 纯 base64 字符串
- `data:image/png;base64,...` 形式的 data URL
- `http://` 或 `https://` 图片 URL
- 对象中的 `b64_json`、`base64`、`image`、`data`、`url`、`image_url.url`

多个路径可以用换行或逗号分隔：

```text
data.*.b64_json
choices.0.message.images.*.url
```

## 示例：OpenAI Images 风格接口

适合返回 `data[].b64_json` 的接口。

### 基础配置

| 配置项 | 示例 |
| :--- | :--- |
| API Base URL | `https://api.example.com` |
| Endpoint | `/v1/images/generations` |
| 请求方法 | `POST` |
| 图片结果路径 | `data.*.b64_json` |
| 图片结果类型 | `auto` |

### 请求头 JSON

```json
{
  "Authorization": "Bearer {api_key}",
  "Content-Type": "application/json"
}
```

如果未配置 API Key，空的 `Bearer` 请求头会被自动忽略。

### 请求体 JSON

```json
{
  "model": "{model}",
  "prompt": "{prompt}",
  "n": 1,
  "response_format": "b64_json"
}
```

## 示例：返回图片 URL 的接口

适合返回 `data[].url` 的接口。

### 请求体 JSON

```json
{
  "model": "{model}",
  "prompt": "{prompt}"
}
```

### 图片结果路径

```text
data.*.url
```

插件会自动下载这些 URL 对应的图片。

## 示例：传入参考图数组

适合图生图接口使用 JSON 字段接收 data URL 数组。

```json
{
  "model": "{model}",
  "prompt": "{prompt}",
  "images": "{reference_images_data_url}"
}
```

如果接口只接收第一张参考图的纯 base64：

```json
{
  "model": "{model}",
  "prompt": "{prompt}",
  "image": "{reference_image_0_base64}"
}
```

## 常见问题

### 提示 `payload_json JSON 解析失败`

请求体不是合法 JSON。注意 JSON 字符串必须使用双引号，不能有尾随逗号。

### 提示 `响应中未找到图片数据`

通常是 `图片结果路径` 与接口响应结构不一致。先查看接口文档和脱敏后的本地响应样本，再调整路径，例如从 `data.*.b64_json` 改为 `images.*.url`。

### 接口返回 200 但插件当作失败

检查 `错误信息路径` 是否误指向普通消息字段。留空时只会尝试 `error.message` 和 `error`。

### 接口成功状态码不是 200

将对应状态码加入 `成功 HTTP 状态码`，例如 `[200, 201, 202]`。

## 自定义异步任务

以下例子假设同一个服务提供提交、查询、下载和取消接口。把地址换成实际服务地址。进入供应商编辑页，选择异步请求模式，基础地址填 `https://api.example.com`，请求方法选 `POST`，路径填 `/v1/jobs`，提交成功码包含 `200` 和 `202`。

| 阶段 | 本例中的上游约定 | 填写位置 |
| --- | --- | --- |
| 提交 | 返回 `{"data":{"id":"job-42"}}` | `submit_json` 的 `task_id_path` |
| 轮询 | `data.status` 为 0 排队、1 运行、2 成功、3 失败、4 取消 | `poll_json` 的状态路径和状态值数组 |
| 取图 | 成功后再查输出地址，读取 `data.images` 各元素的 `url` | `result_json` |
| 取消 | 发送 DELETE，以 `data.cancelled` 判断是否成功 | `cancel_json`，没有此接口时不要启用 |

下方每一节是一个独立编辑框的内容。数字状态和字符串状态需要与实际响应一致。请勿将整段示例粘贴到 `settings.json`。

### 请求头（`headers_json`）

```json
{
  "Authorization": "Bearer {api_key}"
}
```

### 请求体（`payload_json`）

```json
{
  "model": "{model}",
  "prompt": "{prompt}",
  "width": "{width}",
  "height": "{height}"
}
```

### 提交结果（`submit_json`）

```json
{
  "task_id_path": "data.id"
}
```

### 轮询（`poll_json`）

```json
{
  "endpoint": "/v1/jobs/{task_id}",
  "status_path": "data.status",
  "pending_states": [
    0
  ],
  "running_states": [
    1
  ],
  "success_states": [
    2
  ],
  "failure_states": [
    3
  ],
  "cancelled_states": [
    4
  ],
  "position_path": "data.position",
  "progress_path": "data.progress",
  "eta_path": "data.eta",
  "interval_seconds": 5
}
```

### 获取图片（`result_json`）

```json
{
  "endpoint": "/v1/jobs/{task_id}/output",
  "image_path": "data.images.*.url"
}
```

### 取消任务（`cancel_json`）

```json
{
  "enabled": true,
  "method": "DELETE",
  "endpoint": "/v1/jobs/{task_id}",
  "success_path": "data.cancelled"
}
```

### 按上游响应调整示例

| 接口行为 | 配置方法 |
| --- | --- |
| 提交时直接返回图片 | 使用 `sync` 模式，填写图片结果路径，省去轮询 |
| 轮询成功时已经返回图片 | 省略独立结果接口，用顶层图片路径提取 |
| 需要另一次请求取图 | 用 `result_json` 的 `endpoint`、`image_path` 和 `image_type` 指定。返回相对链接时选 `url` |
| 结果图片下载也需要认证 | 在 `download_headers_json` 中填 `{"Authorization":"Bearer {api_key}"}`。只对同源地址发送 |
| 接口返回 200 但业务可能失败 | 配置 `success_path` 和 `success_values`，后者默认为 `[true]`。数字、字符串和布尔值分别匹配 |
| 取消接口仅表示收到请求 | 保持 `confirm_on_http` 关闭。只有明确完成取消时才应视为成功 |

提交时 `{task_id}` 表示插件任务 ID。解析出远端 ID 后，轮询、取图和取消请求中的 `{task_id}` 使用远端值。上例提交返回 `job-42` 时，下一次查询的路径就是 `/v1/jobs/job-42`。

### 带图请求改用文件上传

假设无图时用 JSON 提交，带图时要改发到 `/v1/edit`，每张图使用同名文件字段 `image`。在 `edit_json` 中填写以下内容。

```json
{
  "endpoint": "/v1/edit",
  "multipart_field": "image",
  "body": {"prompt": "{prompt}"}
}
```

带图设置覆盖提交阶段的对应字段。需要额外发送模型名时，把 `"model": "{model}"` 加进上面的 `body`。不要把本地图片路径写进模板。

### 请求字段与超时

- 各阶段可指定 `method`、`endpoint`、`headers`、`query`、`body`、`codes`、`error_path`。未写 `headers` 时继承供应商请求头，填写后整组替换。
- 查询与取图默认 GET，取消默认 DELETE，这些阶段默认接受 HTTP 200。GET 或 DELETE 需要正文时设置 `send_body: true`。
- 轮询默认间隔 5 秒，异步总超时默认 600 秒。超时后可能额外等待最多 8 秒，尝试远端取消。本地停止等待无法保证远端停止计费。
- 提交阶段仅在明确返回 429 且符合重试策略时重试。已经取得远端 ID 时，查询或取图出现临时网络错误、429、5xx 只重试当前阶段。查询和取图应设计为可重复调用。
- 开启重载续跑后，仅对配置一致、已有远端 ID、未产生本地输出且未投递的单图任务继续查询。提交结果不明或已经部分出图时，请先核实上游记录。

### 地址和图片限制

仅填写可信的 HTTP(S) 服务。异步阶段必须与提交地址同源，不自动跟随重定向。跨源图片链接只允许访问公网地址，下载时不继承代理或认证信息。

自定义 HTTP 适配器最多下载 16 个链接。单张图片最多 16 MiB、4000 万像素，单次响应和累计图片分别限制为 24 MiB。

## 模型扩展参数

在模型页声明额外参数及默认值，再在请求模板中显式引用，例如 `{seed}`、`{steps}`。支持 `int`、`float`、`string`、`bool`，可声明数值范围或用 `options` 指定枚举。旧声明中的 `number` 和 `enum` 在启动时自动迁移。参数名可用 `seed`、`negative_prompt`、`steps`、`cfg_scale`、`sampler`、`quality`、`output_format` 和以 `extra_` 开头的扩展名。使用管理员配置的默认值，不会把聊天中的任意字段直接转发给上游。

若要拉取自定义模型目录，参见[模型列表端点示例](model-routing.md#刷新模型)。
