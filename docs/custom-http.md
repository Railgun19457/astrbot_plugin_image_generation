# 自定义 HTTP 接口配置(Beta)

`custom_http` 适配器用于接入插件未内置的图像生成 HTTP 接口。它通过配置模板构造请求，并从响应中按路径提取图片数据。

当前版本主要支持：

- JSON 请求体接口
- JSON 响应中的 base64 图片、data URL 或 HTTP 图片 URL
- 直接返回 `image/*` 二进制图片的接口
- 文生图和通过 JSON 字段传入参考图的图生图

- multipart/form-data 参考图、异步提交与轮询；复杂签名及非 JSON 工作流仍建议独立适配器。

## 快速配置

1. 在“图像模型供应商”中新增 **自定义 HTTP 接口**。
2. 填写 `供应商名称`、`API Base URL`、`Endpoint`、`可用模型列表`。
3. 按接口文档维护 `请求头 JSON`、`查询参数 JSON`、`请求体 JSON`。
4. 设置 `图片结果路径` 和 `图片结果类型`。
5. 在“生图模型”中选择 `供应商名称/模型名称`。

JSON 类型配置项已启用代码编辑器模式，适合编辑复杂 payload。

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

先在「图像供应商 → 通用模板 → 异步任务」把示例导入草稿。以下为同一格式的精简示例，URL 是虚构地址。JSON 编辑框填写字符串解码后的对象；下列文件格式中的 `*_json` 值则为 JSON 字符串。导入不会测试连接。检查所有请求路径后在密钥框填入凭据，完成编辑并保存。

```json
{
  "template_version": 1,
  "provider": {
    "__template_key": "custom_http",
    "name": "provider_a",
    "base_url": "https://api.example.com",
    "available_models": [
      "example-model-v1"
    ],
    "capability_options": [
      "文生图",
      "宽高比",
      "分辨率"
    ],
    "request_mode": "async",
    "endpoint": "/v1/jobs",
    "request_method": "POST",
    "success_status_codes": [
      200,
      202
    ],
    "headers_json": "{\"Authorization\":\"Bearer {api_key}\"}",
    "payload_json": "{\"model\":\"{model}\",\"prompt\":\"{prompt}\",\"width\":\"{width}\",\"height\":\"{height}\"}",
    "submit_json": "{\"task_id_path\":\"data.id\"}",
    "poll_json": "{\"endpoint\":\"/v1/jobs/{task_id}\",\"status_path\":\"data.status\",\"pending_states\":[0],\"running_states\":[1],\"success_states\":[2],\"failure_states\":[3],\"cancelled_states\":[4],\"position_path\":\"data.position\",\"progress_path\":\"data.progress\",\"eta_path\":\"data.eta\",\"interval_seconds\":5}",
    "result_json": "{\"endpoint\":\"/v1/jobs/{task_id}/output\",\"image_path\":\"data.images.*.url\"}",
    "cancel_json": "{\"enabled\":true,\"method\":\"DELETE\",\"endpoint\":\"/v1/jobs/{task_id}\",\"success_path\":\"data.cancelled\"}",
    "task_timeout": 600,
    "retry_policy": "custom",
    "retry_count": 2,
    "retry_backoff_ms": 1000
  }
}
```

### 阶段字段

- `request_mode` 省略为 `sync`。提交沿用基础 URL、请求方法、头、查询、请求体、错误路径和成功码。`submit_json` 可单独覆盖，与同步共用。带图时再用 `edit_json` 浅覆盖；例如 `{"endpoint":"/v1/edit","multipart_field":"image","body":{"prompt":"{prompt}"}}` 会按同一个字段名逐张上传文件，不从模板读取本地路径。
- 各阶段可写 `method`、`endpoint`、`headers`、`query`、`body`、`codes`、`error_path`。未指定头时继承供应商请求头；指定后整组替换。查询与结果默认 GET，取消默认 DELETE，除提交外默认接受 200；GET/DELETE 要带正文时显式设置 `send_body:true`。可用 `success_path` 配合 `success_values`（默认 `[true]`，区分数字和布尔值）判断业务成功。错误不原样回显响应体。
- 提交阶段 `{task_id}` 是本地 ID。异步取得 `task_id_path` 后，轮询、取图、取消中的同名占位符改为远端 ID。轮询的五类状态默认与字段前缀同名，例如 `["success"]`；数字与字符串分别匹配，重复映射会报错。进度、队列位置、剩余秒数仅在实际返回非负数字时展示。
- 图片在最终轮询响应里时省略结果接口。独立 `result_json` 可指定 `image_path`、`image_type` 覆盖顶层图片解析规则。相对 URL 建议用 `image_type:"url"`。若需要鉴权，在 `download_headers_json` 写 `{"Authorization":"Bearer {api_key}"}`，仅同源下载携带。
- `cancel_json.enabled` 默认关闭。只有成功条件满足或管理员明确配置 `confirm_on_http:true` 才把 HTTP 成功视为已取消；仅接收取消请求的服务请勿开启该项。若只收到受理应答，状态是 `cancel_requested`。本地停止、远端失败和远端状态未知不等于远端取消成功，费用以供应商为准。
- 新占位符：`{width}`、`{height}`、`{size}`、`{gif_requested}`，以及管理员声明的[模型扩展参数](model-routing.md)。未指定尺寸时按 1K 正方形计算。发送哪种尺寸格式取决于请求体。模板不执行表达式；未知占位符报错。
- 提交只对明确的 429 按策略等待和重试；遇到不确定结果、业务错误或获得 ID 后不重新提交。查询和结果获取遇到临时网络错误、429、5xx 时仅重试该阶段。请将结果查询设为只读或幂等。异步总超时默认 600 秒，轮询默认 5 秒。触发超时可能额外等待最多 8 秒尝试远端取消。
- 插件历史记录按子请求保存阶段、时间、远端 ID 和配置摘要，不写入密钥原文。启用原有重载续跑后，仅恢复配置一致、有远端 ID、未投递且未产生本地输出的单图在途任务。提交结果未知、部分批次、配置变更或已进入结果处理时停止并提示核实，不自动补发。
- 仅信任管理员定义的 HTTP(S) API 地址，可以是明确指定的内网服务。异步阶段必须同源。禁止自动重定向；跨源结果图仅允许解析到公网地址，独立直连，不继承代理和凭据。单响应及累计图片限制 24 MiB，单图 16 MiB、4000 万像素；最多下载 16 个链接。校验图片内容、解码和适用的 MIME。限制适用于此适配器，非宿主全局网络策略。
