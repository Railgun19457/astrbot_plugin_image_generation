# Codex OAuth 接口配置（OpenAI 账号授权）

`codex_oauth` 适配器在插件内部内置了完整的 OpenAI OAuth2 PKCE 授权与令牌刷新流程，用户无需额外购买 OpenAI API Key，也无需安装任何第三方 OAuth 插件，直接在「通用生图控制台」登录自己的 ChatGPT / OpenAI Codex 账号即可调用 GPT Image 生图与多参考图编辑。

当前版本支持：

- 内置 OpenAI OAuth2 PKCE 授权登录（支持回调 URL、`code#state` 以及导入 Codex CLI 的 `auth.json`）
- 每个供应商的凭据独立保存在插件数据目录的 `codex_oauth/<供应商 ID>/<邮箱>.json`，导出的配置只包含供应商 ID
- 自动刷新过期令牌（并发刷新加锁，并在遇到 HTTP 401 时自动刷新重试一次）
- 支持复制供应商以及在新供应商中选择已有登录。凭据随新供应商保存，各供应商可独立换绑和解除授权
- 一键「自动拉取模型」校验账号授权、拉取可用 Codex 主控模型与 GPT Image 模型列表
- 文生图与多参考图编辑（自动透传当前消息图片、引用图、预设参考图与人设参考图）
- 宽高比映射到 GPT Image 尺寸（`1:1 → 1024x1024`，横图 `16:9 / 4:3 / 3:2 / 5:4 / 21:9 → 1536x1024`，竖图 `9:16 / 3:4 / 2:3 / 4:5 / 1:2 → 1024x1536`）
- 流式 SSE 响应解析（支持大体积 Base64 图片块）与可选 `png` / `jpeg` / `webp` 输出格式

暂不支持：

- GIF 动图输出（Codex OAuth 后端当前拒绝 `output_format="gif"`）
- 显式 `resolution` 档位参数

## 快速配置

1. 打开左侧边栏 **通用生图控制台 → 配置 → 供应商**，点击 **添加供应商**，选择 **Codex OAuth**。
2. 填写供应商名称（默认 `Codex OAuth`）；请求固定直连官方地址 `https://chatgpt.com/backend-api/codex`，如需走代理可填写代理地址（留空时自动沿用容器或系统环境变量代理）。
3. 在 **OpenAI Codex 账号授权** 区块选择 **使用已有登录**，或点击 **获取授权链接** 并在浏览器中完成登录。
4. 如果通过浏览器登录，完成后会跳转到 `http://localhost:1455/auth/callback?code=...&state=...`（远程部署时页面打不开属正常现象），复制地址栏中的**完整回调 URL**，粘贴到页面输入框后点击 **完成授权**（也可直接粘贴 `~/.codex/auth.json` 内容导入）。
5. 点击 **自动拉取模型** 后，可在 **适配器专属参数 → 主控聊天模型覆盖（可选）** 选取账号可用的聊天模型。添加或完成编辑后，点击 **保存并热生效**。
6. 在 **生图模型** 或通过 `/生图模型` 切换到 `Codex OAuth/gpt-image-2.6-sunburst` 即可生图。

授权后可在账号卡片点击 **查询 Codex 额度**，查看账号套餐额度的剩余比例及重置时间。查询结果无法用于换算剩余生图张数。

## 凭据保存

旧版根目录中的 `codex_oauth_credentials.json` 会在启动时自动迁移。能读取到邮箱时，文件按邮箱命名。旧凭据或导入令牌缺少邮箱时，该供应商目录内使用 `unknown-email.json`。复制或复用同一次登录时，插件统一刷新这次登录的令牌，并更新各供应商自己的凭据文件。

## 专属配置项

| 配置键 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `proxy` | `""` | 可选 HTTP 代理；留空时自动继承容器/系统的 `HTTP_PROXY` / `HTTPS_PROXY`。 |
| `controller_model` | `""` | 调用 Codex Responses 的主控聊天模型（如 `gpt-6.2-sol`、`gpt-5.4`）；可从账号的模型列表选择，留空时自动选择。 |
| `output_format` | `""` | 可选 `png`、`jpeg`、`webp`；留空由后端决定。 |

## 模型名解析规则

在 **可用模型列表** 中选择的模型按以下规则组装请求：

- 以 `gpt-image-` 开头（如 `gpt-image-2.6-sunburst`、`gpt-image-2.6-flare`、`gpt-image-2.5-sunburst`、`gpt-image-2.5-flare`、`gpt-image-2`）：写入 `image_generation` 工具的 `model` 字段，主控模型取 `controller_model` 或账号自动探测的默认模型。
- `default`：使用自动探测的主控模型与默认 `gpt-image-2.6-sunburst`。
- 其他模型名（如 `gpt-6.2-sol`、`gpt-5.4`）：直接作为主控模型发送，并调用默认 GPT Image 工具生图。

## 合规与风险提示

> [!WARNING]
> 本适配器通过复用 OpenAI Codex CLI 的 OAuth2 PKCE 流程接入非公开文档化的 `chatgpt.com/backend-api/codex/responses` 订阅后端，**并非官方公开的 OpenAI Platform API**。
>
> - **服务条款风险**：使用非官方客户端或自动化机器人调用 ChatGPT / Codex 订阅后端可能违反 OpenAI 服务条款（Terms of Use），存在触发风控、限流、功能受限或账号封禁的风险。
> - **稳定性风险**：私有后端的请求格式、响应结构与模型列表可能随时变更或失效，无法保证长期可用。
> - **使用边界**：本功能仅面向个人学习、测试与单人自用，**严禁用于群聊公开共享、多人共用或商业分发**；如需长期稳定且完全合规的接入，请使用官方按量付费的 OpenAI API Key 渠道。
> - **免责声明**：启用本功能即表示你已充分了解上述风险，因使用本功能导致的任何账号异常或损失需由使用者自行承担。

## 安全提示

- 回调地址中的 `code` 与本地 `codex_oauth/` 下的凭据文件均属于敏感凭据，请勿发到群聊、公开日志或截图分享。
- 避免将同一份 `refresh_token` 同时交给不同的插件实例或外部服务并发刷新，否则可能因 OpenAI 令牌轮换导致旧令牌失效；建议在通用生图控制台独立完成一次 OAuth 登录。
