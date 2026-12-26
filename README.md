# 通用生图插件 (Image Generation)

![:name](https://count.getloli.com/@astrbot_plugin_image_generation?name=astrbot_plugin_image_generation&theme=miku&padding=7&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

面向 AstrBot 的通用图像生成插件，支持多供应商、文生图、图生图、LLM 工具调用、预设/人设、任务队列、限流、历史记录和安全审核。

> **v2.4.0** · 需要 AstrBot ≥ 4.30.4。查看[更新日志](CHANGELOG.md)。

## 2.4.0 使用说明

在「配置 → 图像供应商」接入服务并选择模型，在「模型管理」设置默认模型、别名、标签和单模型能力。在「路由与回退」试算自动选择。试算只检查配置，不调用模型。原配置沿用，更新后请刷新控制台。

从顶栏进入「人设」或「预设」，编辑后点「保存并生效」。复制、确认删除和批量更新会立即保存，卡片可直接带入生成页。模板只绑定已保存的模型。切换顶栏保留配置草稿，修改供应商和模型后仍需点「保存并热生效」。

「指令与 LLM 工具」可以搜索快捷指令和检查重名。「路由与回退」可分别允许手动指定和模板绑定的模型切换到同名渠道，默认关闭。详见[模型选择与故障回退](docs/model-routing.md)。

```text
/生图:动漫 --edit --ratio 16:9 --resolution 2K --count 2 -- 换成夜景
/生图 --model anime --preset "电影感" --persona 看板娘 --size 1216x832 -- 海边散步
/生图 -- 设计海报 2026
/生图重发 任务ID
```

命名参数放在正文前，可调整顺序。单独的 `--` 结束解析，保护正文中的数字和模板名称。指定像素与比例、分辨率互斥。保留旧版末尾简写。

LLM 工具默认由插件直接发图。「指令与 LLM 工具」可开启 AI 投递，同时启用生图和任务工具后使用 AstrBot 后台任务。AI 可以选择不发送，用户可用任务 ID 手动重发。平台发送返回值只能表示框架已接受请求，不能证明收件人已查看。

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
| `/生图 <预设/人设...> [额外提示词] [数量]` | 生成图片；末尾单独数字为数量，未写提示词时可使用引用/转发文字。 |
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

## 模板快捷指令

1. 从顶栏进入「预设」或「人设」，展开「模板库设置」并打开「启用预设与人设快捷指令」。此开关统一控制所有模板，不影响模型快捷指令。
2. 编辑模板，指令名留空时使用模板名。若填写别名，只启用所填名称；要保留原名，请一并填入。点击「保存并热生效」。
3. 例如，人设名为「看板娘」且已配置提示词，可发送 `/看板娘` 或 `/看板娘 森林夜景`。组合多个模板仍用 `/生图`。

快捷指令名称冲突时，新增预设会被拒绝，已保存的预设保持不变。新安装默认关闭。升级后首次切换前沿用旧设置，关闭开关会保留别名。自定义生图指令、模型和模板快捷指令均会避让已启用的标准命令；停用插件或禁用命令后可复用名称，重新启用后原命令优先。详见[配置说明](docs/configuration.md)。

## 使用示例

「模型管理」可配置额外生图指令，例如 /画图；「预设与人设」可绑定默认生图模型。支持在提示词末尾指定像素，例如 /画图 夜景 1216x832。详见[尺寸策略与模板优先级](docs/model-routing.md)。

```text
/生图 一只在森林里野餐的兔子
/生图 手办化 看板娘 夜景 微笑 3
/生图 猫 16:9 2K 3
/生图:动漫 一只猫
/生图:写实 城市夜景
/生图:自动 精美插画
/动漫生图 一只猫
```

后四例需先配置相应别名、自动选择或快捷指令。尺寸参数识别、引用/转发取词和任务管理规则见 [使用说明](docs/usage.md)。

## 插件间公共 API

从 v2.2.0 起，插件通过 AstrBot ≥ 4.30.4 的 `image-generation` 服务提供 `list_models`、`submit_generation_task`、`get_generation_task`、`cancel_generation_task`、`wait_generation_result` 和 `generate_image_files`。调用方通过服务句柄异步调用并读取字典结果。详见[公共 API 文档](docs/public-api.md)。

## 开发

PR 请提交到 `dev` 分支，不要直接提交到主分支。

[后端架构与验收范围](docs/architecture.md)列出了各模块的职责、任务 ID 和并发控制方式。

### 离线回归

在具备 AstrBot ≥ 4.30.4 和插件依赖的 Python 3.12 环境中安装 pytest。将仓库目录命名为 `astrbot_plugin_image_generation`，把其父目录加入 `PYTHONPATH`。从独立临时工作目录执行 `python -m pytest /path/to/astrbot_plugin_image_generation/regression -q`（隔离宿主初始化产生的数据）。在仓库内运行 `node --test regression/*.test.mjs`。接口测试使用本地 HTTP 模拟服务，不需要账号。

### 本地宿主验收

从插件仓库根目录运行 `python regression/host_smoke.py`。需要能导入 AstrBot 及其依赖。本次使用 AstrBot 4.30.5 验证。脚本在新进程的临时目录内运行，使用本地 HTTP 服务，输出 `HOST SMOKE OK` 表示场景断言通过。

### 页面构建

WebUI 页面使用 Vue 3 + Vuetify 3，源码位于 `frontend/`，构建产物位于 `views/dashboard/`。

修改 `frontend/` 后必须重新构建并提交产物，插件安装流程不会执行构建：

```bash
cd frontend
npm install
npm run build
```

页面运行在 sandbox iframe 中，所有请求都必须经 `window.AstrBotPluginView`（见 `frontend/src/bridge.js`）；主题色从 `frontend/src/theme/index.js` 复制自 AstrBot 主站，主站主题变更后需要同步。图标使用 `@mdi/js`，模板中必须写成 `$alias` 形式（如 `icon="$refresh"`），可用别名见 `frontend/src/theme/index.js`。
