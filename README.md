# 通用生图插件 (Image Generation)

![:name](https://count.getloli.com/@astrbot_plugin_image_generation?name=astrbot_plugin_image_generation&theme=miku&padding=7&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

在 AstrBot 中用指令、自然语言或控制台生成和编辑图片。可以为不同会话选择模型，把常用画风和角色保存为模板，也可以让插件根据参考图、尺寸等条件自动选模。

> 需要 AstrBot ≥ 4.30.4 · [更新日志](CHANGELOG.md) · [升级须知](CHANGELOG.md#升级前必读)

## 快速开始

1. 打开 AstrBot 左侧的「通用生图控制台」，进入「配置 → 图像供应商」，点击「添加供应商」。
2. 按服务提供的[接口类型](#适配器)选择适配器，填写地址和凭据，添加一个支持文生图的模型，点击「保存配置」。
3. 在聊天中发送 `/生图模型`，确认列表中能看到刚添加的模型。再试一条命令。

```text
/生图 一只橘猫趴在窗台上，阳光透过百叶窗
```

使用多个模型时，在「配置 → 路由与回退 → 模型路由」设置全局默认。只想在当前会话换模型，用 `/生图模型 <序号>`。

## 功能

- **文生图与图片编辑**　输入提示词生成图片，或回复现有图片并说明修改要求。可指定数量、比例和分辨率，部分接口支持精确像素和 GIF。
- **预设与人设**　用预设保存画风和构图，用人设保存角色描述与多张参考图。一次生图可以组合多个模板，也可以给模板指定模型。
- **快捷指令**  支持为指令配置别名并附加生图参数,如固定提示词、尺寸、数量、模型、预设等。
- **多供应商与自动选模**　把多个渠道归到同一个模型下，按能力和优先级选择。可在路由画布上试算分流规则，分别设置重试、换渠道和换模型的条件。
- **任务与图库**　查看排队进度、实际使用的模型和出图结果，取消进行中的任务。可分别配置历史记录、图片保留和重载续跑。
- **LLM 工具**　让 AI 查询模型和模板、管理生图任务、预览候选图并按编号发送原图，也可引用历史图片继续创作或静默生成中间素材。
- **用量与审核**　设置会话访问权限、请求频率、群聊与个人每日额度，并对提示词和生成图片进行审核。

## 命令

| 命令 | 作用 |
| --- | --- |
| `/生图`、`/生图 [参数] 提示词` | 查看帮助或提交任务。可省略参数块，也可使用引用或转发文字。 |
| `/生图模型` | 列出自动路由、逻辑模型、指定供应商渠道和当前选择。 |
| `/生图模型 <序号>`、`/生图模型 重置` | 为当前会话选择模型，或恢复跟随全局默认。 |
| `/生图模型 全局 <序号>` | 管理员修改全局默认。 |
| `/生图任务`、`/生图任务 <编号或任务ID>` | 查看进行中的任务或指定任务详情。已结束的任务使用完整 ID。 |
| `/生图取消 <编号或任务ID>` | 请求取消当前会话中排队或运行的任务。 |
| `/预设` | 列出预设、人设和关联的快捷指令。 |
| `/预设 添加 名称:内容`、`/预设 删除 名称` | 新建、覆盖或删除文字预设。 |

## 适配器

升级前请备份插件数据目录。启动时自动迁移设置和任务记录，详见[适配器 V2 升级、使用与开发指南](docs/adapter-v2.md)。

先看供应商给出的请求路径和认证方式，再选择适配器。同一个模型可能通过不同协议提供，勾选能力之前请确认所用接口和账号实际支持。

| 适配器 | 适用接口 | 配置要点 |
| --- | --- | --- |
| `gemini` | Gemini 原生 `generateContent` | 选择支持图片输出的模型，按需开启参考图和尺寸。 |
| `openai_chat` | OpenAI 兼容 `chat/completions` | 可设置提示词前缀、输出模态和额外请求体。 |
| `openai` | OpenAI Images | GPT Image 系列，支持静态尺寸与参考图编辑。[GIF 配置](docs/configuration.md#openai-gif-动图) |
| `volcengine_ark` | 火山方舟 Seedream | 区分标准接口和 Agent Plan 的路径与凭据。 |
| `gitee_ai` | Gitee AI Images | 按参考图自动选择生成或编辑，也可手动指定接口模式。 |
| `siliconflow_adapter` | SiliconFlow Images | 按模型配置反向提示词、推理步数和提示词遵循强度。 |
| `agnes_ai` | Agnes AI Images | 选择与账号匹配的国际版或中国版地址。 |
| `grok` | xAI Images | 区分单图与多图编辑请求。 |
| `codex_responses` | [Codex Responses](docs/codex-responses.md) | 使用 API Key，要求服务能返回同步图像结果。 |
| `codex_oauth` | [Codex OAuth](docs/codex-oauth.md) | 在控制台登录授权，区分主控模型与图像模型。 |
| `modelscope` | [ModelScope API-Inference](docs/modelscope.md) | 异步提交并轮询，按模型配置尺寸映射。 |
| `custom_http` | [自定义 HTTP](docs/custom-http.md) | 自行定义同步响应、异步轮询、参考图上传和结果提取。 |
| `novelai` | NovelAI V5 Full | 支持精准参考和单图编辑，每张图最多提交一次。[配置说明](docs/adapter-v2.md#novelai) |
| `comfyui` | [ComfyUI](docs/comfyui.md) | 上传 API 格式工作流，映射提示词、参考图和尺寸节点。 |

## 文档

| 想完成的事 | 阅读 |
| --- | --- |
| 写生图命令、引用图片、查询和取消任务 | [使用说明](docs/usage.md) |
| 接入供应商、设置额度与审核、配置工具和投递 | [控制台与配置](docs/configuration.md) |
| 比较渠道、配置自动路由、排查重试与回退 | [模型选择与故障回退](docs/model-routing.md) |
| 从其他插件调用并取得本地图片 | [公共 API](docs/public-api.md) |


## 插件间公共 API

通过 AstrBot 的 `image-generation` 服务查询模型、提交任务、查看进度、取消或等待结果。只需要本地文件时可直接调用 `generate_image_files()`。调用方负责发送结果，用户请求需传入真实会话和发送者。见[接入示例与接口契约](docs/public-api.md)。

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

页面运行在 sandbox iframe 中，所有请求都必须经 `window.AstrBotPluginView`（见 `frontend/src/bridge.js`）；

主题色从 `frontend/src/theme/index.js` 复制自 AstrBot 主站，主站主题变更后需要同步。

图标使用 `@mdi/js`，模板中必须写成 `$alias` 形式（如 `icon="$refresh"`），可用别名见 `frontend/src/theme/index.js`。
