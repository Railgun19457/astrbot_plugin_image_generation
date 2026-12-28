# Codex Responses 接口配置

如果服务要求使用 Bearer API Key、接收 Responses 请求，并在同一次 HTTP 响应里返回 `image_generation_call` 的结果，请使用 `codex_responses`。插件构造请求并提取图片，支持文字输入和参考图编辑。

| 你拿到的接口 | 选择 |
| --- | --- |
| Responses 同步 JSON，返回图片数据 | 本文的专用适配器 |
| 账号登录授权、Codex 流式后端 | [Codex OAuth](codex-oauth.md) |
| `/v1/images/generations` 或 `/v1/images/edits` | [OpenAI Images](../README.md#适配器) |
| 返回任务 ID，再轮询取图 | [自定义 HTTP](custom-http.md#自定义异步任务) |

此适配器不发送宽高比和分辨率，不处理 SSE，也不会把 API Key 附加到结果图片的下载地址。

## 快速配置

1. 在「通用生图控制台 → 配置 → 图像供应商」新增 Codex Responses，名称例如 `绘图站`。
2. 将服务根地址和请求路径分开填写。默认路径是 `/codex/responses`，使用标准路径时填 `/v1/responses`。
3. 填入该服务的 API Key 和可调用的模型 ID。下文的 `example-model` 仅为占位符。
4. 点击「保存配置」，再用 `/生图 [模型:绘图站/example-model] 一只橘猫` 验证。请把模型 ID 换成刚配置的真实值。

实际请求地址由接口地址和接口路径直接拼接，不再猜测或改写路径：

| 接口地址 | 接口路径 | 实际请求地址 |
| :--- | :--- | :--- |
| `https://api.example.com` | `/codex/responses` | `https://api.example.com/codex/responses` |
| `https://api.example.com` | `/v1/responses` | `https://api.example.com/v1/responses` |
| `https://chatgpt.com/backend-api` | `/codex/responses` | `https://chatgpt.com/backend-api/codex/responses` |

接口地址必须是 `http://` 或 `https://` URL，且不能包含查询参数或片段。不要把完整接口路径填进接口地址。

## 固定请求格式

每张图片都会发起一个独立请求；插件现有的多图任务会按请求级并发配置调度这些请求。

请求头：

```http
Authorization: Bearer <API Key>
Content-Type: application/json
```

请求体固定为：

```json
{
  "model": "example-model",
  "input": "生成一张图片：白色背景中央有一个小的纯蓝色实心圆，不要文字。",
  "tools": [
    {
      "type": "image_generation",
      "output_format": "png"
    }
  ]
}
```

其中 `input` 使用插件经过预设、人设和附加提示词合并后的最终文本。文本生图不会额外添加 `messages`、`prompt`、`n`、`stream`、`modalities`、`size`、参考图或尺寸字段。工具声明会固定带 `output_format: "png"`。

## 图像编辑请求

当用户发送、引用或通过 LLM 工具/公共 API 提供参考图时，插件会复用既有的参考图收集、大小校验、文件类型校验、去重和转换链路，并把每张 `ImageData` 按原顺序编码为 `data:<mime>;base64,...`。此时请求使用 Responses 多模态 `input`：

```json
{
  "model": "example-model",
  "input": [
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "将这张图片改成赛博朋克夜景风格，保留人物姿势和画面构图。"
        },
        {
          "type": "input_image",
          "image_url": "data:image/jpeg;base64,<YOUR_BASE64_IMAGE>"
        }
      ]
    }
  ],
  "tools": [
    {
      "type": "image_generation",
      "output_format": "png"
    }
  ]
}
```

编辑请求和文生图使用相同的返回路径。

```text
response.output[i].type == image_generation_call
response.output[i].result
```

标准响应的 `result` 包含 Base64 编码的图片数据。

- 直接发送或引用图片后，可使用 `/生图 [编辑] <编辑要求>`。
- LLM 工具的 `reference_images`、`avatar_references` 和带图片的人设会进入同一条图生图链路。
- 插件公共 API 的 `reference_image_sources` 和 `reference_image_data` 也会进入同一条图生图链路。
- 多张参考图会全部按顺序作为 `input_image` 发送；若当前账号或模型限制多图，请只提供一张参考图，插件不会静默截断。

宽高比和分辨率当前仍不会加入 Codex 请求。

## 响应格式

首选解析的标准 Responses 响应形态：

```json
{
  "id": "resp_example",
  "status": "completed",
  "error": null,
  "output": [
    {
      "type": "reasoning"
    },
    {
      "type": "image_generation_call",
      "status": "generating",
      "revised_prompt": "...",
      "result": "<Base64 编码的 PNG 图像数据>"
    },
    {
      "type": "message",
      "status": "completed",
      "role": "assistant",
      "content": [
        {
          "type": "output_text",
          "text": "..."
        }
      ]
    }
  ]
}
```

插件会扫描所有 `output` 项，筛选 `type` 为 `image_generation_call` 的项目，再优先读取其 `result`。即使该调用项的 `status` 仍是 `generating`，只要同一响应已经给出可解码的 `result`，插件仍会将其作为图片结果处理。

`result` 可以是：

- 纯 Base64 图像数据
- `data:image/png;base64,...` 形式的 data URL
- 可公开下载的 `http://` 或 `https://` 图片 URL

为兼容常见中转实现，插件也会尝试 `result_b64`、`b64_json`、`base64`、`url`、顶层等价字段以及 `data[*]` 下的图片字段。

如果接口只返回任务 ID、`202 Accepted`、SSE 事件流，或者图片 URL 下载需要另一种认证方式，则此专用适配器不会完成图片生成；这类协议需要独立的异步/流式适配器。

## 能力边界

带图时发送含 `input_image` 的多模态输入，无图时发送字符串 `input`。此适配器不传入比例、分辨率或原生像素尺寸。路由筛选时，明确指定这些条件可能导致该渠道被排除。请先用不带尺寸的请求验证协议。

## 排障

| 现象 | 检查方法 |
| --- | --- |
| 地址未配置或 404 | 检查根地址与路径拼接结果，尤其是重复的 `/v1` 和误填的临时查询链接 |
| 401 或 403 | 检查密钥、模型权限和 Bearer 认证要求 |
| `Server disconnected` | 核对供应商、反向代理和客户端的读取超时。先查上游是否已经创建任务，避免重复计费 |
| HTTP 成功但没有图片 | 查看脱敏响应中的 `output[*].type` 和 `result`。返回任务 ID 的接口请改用[异步 HTTP](custom-http.md#自定义异步任务) |
| 结果链接下载失败 | 检查链接有效期和访问条件。下载时不转发生成接口的 Authorization 头，可让上游直接返回 Base64 |
| 图片已生成但聊天里没有收到 | 先查任务中的审核及投递记录，再查平台发送链路。LLM 生图还要检查[投递设置](configuration.md#结果由谁发送) |
