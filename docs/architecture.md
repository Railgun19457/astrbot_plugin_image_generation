# 2.4.0 生图流程与维护说明

## 从请求到结果

| 环节 | 主要入口 | 维护边界 |
| --- | --- | --- |
| 接收请求 | `core/commands`、`core/llm`、`core/page`、`core/api` | 各入口解析自己的参数、来源与身份。聊天指令的语法只在 `commands/parser.py` 处理 |
| 生成准备 | `core/generation/preparation.py`、`core/templates`、`core/references` | 限制和审核预检，展开模板。区分明确指定的素材和可选来源，保序去重 |
| 确定模型 | `core/routing/catalog.py`、`policy.py`、`preview.py` | 计算能力、候选顺序和可回退范围。试算及渠道对比只读取草稿 |
| 提交任务 | `core/generation/submission.py`、`staging.py` | 通过 GenerationIntent 建立任务和执行计划。预留额度，暂存必要素材，入队失败时回滚 |
| 执行请求 | `core/generation/executor.py`、`core/adapters` | 按子请求记录尝试。GenerationRequest 保存适配器输入，AttemptRuntime 传递调度、回调和远端任务状态 |
| 任务状态 | `core/tasks/manager.py`、`runtime.py`、`transitions.py` | 管理队列、运行许可、状态转换及终态通知。TaskRuntime 的异步对象只驻留内存 |
| 结果交付 | `core/delivery`、`core/tasks/receipts.py` | 校验访问范围，只允许投递审核通过的产物。发送前占用，按批次记录结果。超时后需用户核对再明确重发 |
| 持久化 | `core/tasks/history.py`、`store.py`、`usage.py` | 快照与增量文件按 ID 对应，额度单独结算。对外展示使用 TaskSnapshot，按入口裁剪字段 |
| 清理和恢复 | `core/generation/completion.py`、`recovery.py` | 结算、清理暂存素材、失败通知。重启时重新检查模型和必要素材，避免向未知状态的远端任务重复提交 |

## 两层并发限制

完整任务的上限由 `max_running_generation_tasks` 控制。一个任务可包含多个子请求，模型调用还受 `max_concurrent_tasks` 及供应商调度组约束。调低并发数不会撤销已发放的许可。旧生成器会等待任务空闲再关闭。

## 身份和通知

一个插件任务使用同一个本地任务 ID 查进度、结算和重发。AstrBot 的后台工具 ID 用于关联工具提交及唤醒，供应商的远端任务 ID 用于轮询。三个 ID 的使用范围不同。

LLM 工具默认由插件直接交付。开启 AI 投递后，后台工具等待任务结束，成功时将本地任务 ID 提供给 AI。任务工具在投递前核对申请人和来源会话。失败通知由插件统一处理。平台接收请求后若未返回确认，插件无法判定用户是否收到图片。

## 验收边界

`regression/host_smoke.py` 使用临时目录、独立数据库、AstrBot 插件管理器、工具执行器和本机 HTTP 服务。脚本验证以下场景。

- 首次加载、热更新、宿主重载，检查任务记录、路由数量及工具注册。
- OpenAI Images 协议端返回 429 后，通过另一个渠道生成同名模型的结果。
- 构造 QQ 官方群聊事件，校验发言人头像、成员 OpenID 大小写、头像下载和超限响应。
- 同群两位成员同时生成，核对后台任务和唤醒的关联，拒绝跨用户投递，并发调用只发一次。
- 12 个任务中途把 HTTP 并发上限从 2 降到 1，检查旧请求、新请求及最终许可数。

测试截获唤醒和消息发送，图片由本机 HTTP 服务提供。真实 QQ 账号收到的头像字段、实际消息回执、模型决定是否投递和供应商计费行为仍需线上验收。
