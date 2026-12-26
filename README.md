# 通用生图插件 (Image Generation)

![:name](https://count.getloli.com/@astrbot_plugin_image_generation?name=astrbot_plugin_image_generation&theme=miku&padding=7&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

面向 AstrBot 的通用图像生成插件，支持多供应商、文生图、图生图、LLM 工具调用、预设/人设、任务队列、限流、历史记录和安全审核。

> **v2.4.0** · 需要 AstrBot ≥ 4.30.4。查看[更新日志](CHANGELOG.md)。

## 2.4.0 使用说明

在「配置 → 图像供应商」接入服务并选择模型，在「模型管理」设置默认模型、别名、标签和单模型能力。在「路由与回退」试算自动选择。试算只检查配置，不调用模型。原配置沿用，更新后请刷新控制台。

从顶栏进入「人设」或「预设」，编辑后点「保存并生效」。复制、确认删除和批量更新会立即保存，卡片可直接带入生成页。模板只绑定已保存的模型。切换顶栏保留配置草稿，修改供应商和模型后仍需点「保存并热生效」。

逻辑模型可按策略切换兼容渠道，指定 `供应商/模型` 锁定单一渠道。详见[模型选择与故障回退](docs/model-routing.md)。

```text
/生图 [动漫 编辑 16:9 2K 2] 换成夜景
/生图 [模型:anime 预设:"电影感" 人设:看板娘 1216x832] 海边散步
/生图 设计海报 2026
```

只解析开头一个参数块，顺序不限。正文以括号开头时用空块 `[]`。像素尺寸与比例、分辨率互斥。

LLM 生图默认由 AI 决定是否发图。生图和任务工具同时启用时，AstrBot 在后台任务完成后唤醒 AI。关闭「由 AI 决定何时发送结果」或停用任务工具后，插件直接发送。AI 可以选择不发送。平台发送返回值只能表示框架已接受请求，不能证明收件人已查看。

## 功能

- **多供应商与多适配器**：内置 Gemini、OpenAI Chat/Images、火山方舟、Gitee AI、硅基流动、Agnes AI、Grok、Codex Responses、ModelScope、自定义 HTTP 和 ComfyUI 工作流；每个供应商可独立配置接口、代理、密钥、模型和能力，密钥处理及重试策略按适配器区分。
- **模型选择与调度**：可单次指定模型，或按能力和标签自动选择。供应商可分组设置并发、请求间隔和重试策略。
- **文生图与图生图**：自动收集当前消息、引用消息、@ 用户头像、预设参考图和人设参考图；模型不支持图生图时自动忽略参考图。
- **引用/转发取词**：引用消息或合并转发卡片会取第一层文字并入提示词（最多 1000 字符），不取其中的图片。
- **任务体系**：支持多图生成、请求级并发、任务级队列和分批发送；可查看/取消任务，任务历史与生成图片均可持久化。
- **LLM 工具**：支持通过自然语言生成图像、管理预设和生图任务。
- **预设与人设**：预设模板支持提示词、宽高比、分辨率和参考图；预设与人设均可绑定模型。人设支持多张参考图、调整顺序和逐张移除，兼容旧单图配置。
- **限制与审核**：会话黑名单、管理员/白名单绕过、会话频率限制、群聊与个人双层每日额度、参考图大小限制；支持屏蔽词与 AI 提示词/图片审核。
- **插件间公共 API**：通过 AstrBot 插件服务查询模型、提交和管理任务、获取本地图片路径。

## 命令

| 命令 | 说明 |
| :--- | :--- |
| `/生图 [参数] 提示词` | 参数块可省略，也可以使用引用或转发文字。 |
| `/生图任务` | 查看当前会话进行中的任务（带编号）。 |
| `/生图任务 <编号或任务ID>` | 查看任务详情。 |
| `/生图取消 <编号或任务ID>` | 取消排队或运行中的任务。 |
| `/生图模型` | 查看可用模型和当前模型。 |
| `/生图模型 <序号>` | 切换模型并立即刷新运行时配置。 |
| `/预设` | 查看所有预设和人设。 |
| `/预设 添加 <名称:内容>` | 添加或覆盖预设，支持中英文冒号。 |
| `/预设 删除 <名称>` | 删除预设。 |

## 适配器

| 适配器 | 接口 | 文生图 | 图生图 | 尺寸 | 说明 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `gemini` | Gemini 原生 `generateContent` | ✅ | ✅ | ✅ | Gemini 原生图像生成接口。 |
| `openai_chat` | OpenAI 兼容 `chat/completions` | ✅ | ✅ | ❌ | 通用 Chat 生图，可配置提示词前缀、输出模态和额外请求体。 |
| `openai` | Images `/v1/images/generations`、`/edits` | ✅ | ✅ | ✅ | GPT Image 2 系列；支持参考图编辑、静态 1K/1.5K/2K/4K，以及 GIF 动图输出（需模型与账号支持，详见[设置](docs/configuration.md#openai-gif-动图)）。 |
| `volcengine_ark` | 方舟 `/api/v3`、Agent Plan `/api/plan/v3` | ✅ | ✅ | ✅ | Seedream 5.0 Pro / Flash，支持两种接口模式。 |
| `gitee_ai` | `/v1/images/generations`、`/edits` | ✅ | ✅ | ✅ | 可自动或手动选择生成/编辑接口。 |
| `siliconflow_adapter` | SiliconFlow Images API | ✅ | ✅ | ✅ | 支持 Kolors、Qwen-Image 等，可配置反向提示词、步数。 |
| `agnes_ai` | Agnes AI Images API | ✅ | ✅ | ✅ | `agnes-image-2.0/2.1/2.5-flash`，支持国际版/中国版。 |
| `grok` | xAI Images API | ✅ | ✅ | ✅ | 单图用 `image`，多图用 `images`（最多 3 张）。 |
| `codex_responses` | Codex / OpenAI Responses API | ✅ | ✅ | ❌ | 固定 Responses 请求，仅支持同步结果。 |
| `codex_oauth` | OpenAI Codex OAuth（内置 PKCE 授权） | ✅ | ✅ | 宽高比 | 控制台直接登录 OpenAI 账号调用 GPT Image 与多图编辑，无需 API Key，详见 [Codex OAuth 配置](docs/codex-oauth.md)。 |
| `modelscope` | API-Inference + 任务轮询 | ✅ | 按配置 | 按配置 | 异步提交与轮询，详见 [ModelScope 配置](docs/modelscope.md)。 |
| `custom_http` | 可配置的同步、异步 HTTP 接口 | ✅ | ✅ | ✅ | 高级模板，详见 [自定义 HTTP 配置](docs/custom-http.md)。 |
| `comfyui` | ComfyUI `/prompt` + `/history` | ✅ | 按配置 | 按配置 | 上传 API 格式工作流并轮询结果，详见 [ComfyUI 配置](docs/comfyui.md)。 |

> 能力以“模型能力”配置为准。未勾选的能力不会在请求中使用，LLM 工具参数也会按当前能力动态隐藏。

## 文档
> 具体配置细节见如下文件（如在AstrBot打不开，可以到仓库查看）
- [单次选模、供应商调度与模板](docs/model-routing.md)：别名、快捷指令、自动选择、模型发现和调度组。
- [配置说明](docs/configuration.md)：所有配置项、默认值、占位符与适配器专属参数。
- [使用说明](docs/usage.md)：尺寸参数识别、引用/转发取词、任务体系。
- 接口配置：[ModelScope](docs/modelscope.md) · [Codex Responses](docs/codex-responses.md) · [Codex OAuth](docs/codex-oauth.md) · [自定义 HTTP](docs/custom-http.md) · [ComfyUI](docs/comfyui.md)

## 快捷指令

在「指令与 LLM 工具」新增快捷指令，选择生图、生图模型、生图任务、生图取消或预设。输入一个或多个不带前缀的别名并回车，保存后生效。每条可以独立停用。名称须唯一，不能占用宿主命令或调用其他快捷指令。

## 使用示例

生图快捷指令可设置前置提示词和默认参数。使用 `/画图 [夜景 1216x832]` 可临时覆盖。

```text
/生图 一只在森林里野餐的兔子
/生图 [手办化 看板娘 3] 夜景 微笑
/生图 [16:9 2K 3] 猫
/生图 [动漫] 一只猫
/生图 [写实] 城市夜景
/生图 [自动] 精美插画
/动漫生图 一只猫
```

后四例需先配置相应别名、自动选择或快捷指令。尺寸参数识别、引用/转发取词和任务管理规则见 [使用说明](docs/usage.md)。

## 插件间公共 API

从 v2.2.0 起，插件通过 AstrBot ≥ 4.30.4 的 `image-generation` 服务提供 `list_models`、`submit_generation_task`、`get_generation_task`、`cancel_generation_task`、`wait_generation_result` 和 `generate_image_files`。调用方通过服务句柄异步调用并读取字典结果。详见[公共 API 文档](docs/public-api.md)。

## 开发

PR 请提交到 `dev` 分支，不要直接提交到主分支。

### 页面构建

WebUI 页面使用 Vue 3 + Vuetify 3，源码位于 `frontend/`，构建产物位于 `views/dashboard/`。

修改 `frontend/` 后必须重新构建并提交产物，插件安装流程不会执行构建：

```bash
cd frontend
npm install
npm run build
```

页面运行在 sandbox iframe 中，所有请求都必须经 `window.AstrBotPluginView`（见 `frontend/src/bridge.js`）；主题色从 `frontend/src/theme/index.js` 复制自 AstrBot 主站，主站主题变更后需要同步。图标使用 `@mdi/js`，模板中必须写成 `$alias` 形式（如 `icon="$refresh"`），可用别名见 `frontend/src/theme/index.js`。
