# 开发指南

从 `dev` 分支开始开发，PR 的目标分支也选 `dev`。本文面向插件维护者。其他插件调用生图服务请看[公共 API](public-api.md)，部署和升级请看[控制台与配置](configuration.md)。

## 先确定改动归属

| 要改什么                         | 从哪里开始                                                                                     | 分工                                       |
| -------------------------------- | ---------------------------------------------------------------------------------------------- | ------------------------------------------ |
| 插件生命周期和宿主事件           | [main.py](../main.py)                                                                          | 注册入口、组装服务和释放资源               |
| 命令、LLM 工具、插件调用、控制台 | [commands](../core/commands/)、[llm](../core/llm/)、[api](../core/api/)、[page](../core/page/) | 解析输入、识别调用者并转换为统一请求       |
| 模型选择和能力判断               | [routing](../core/routing/)                                                                    | 合并能力与默认值，校验参数、尺寸和候选渠道 |
| 提交、执行和恢复                 | [generation](../core/generation/)                                                              | 组织审核、额度、队列、重试与回退           |
| 任务记录和发送                   | [tasks](../core/tasks/)、[delivery](../core/delivery/)                                         | 保存任务状态，跟踪图片投递结果             |
| 上游协议                         | [adapters/providers](../core/adapters/providers/)                                              | 鉴权、请求体、专属图片处理、响应解析       |
| 配置与升级                       | [config](../core/config/)、[schema](../core/schema/)、[migrations](../core/migrations/)        | 读写当前格式、编译声明、转换旧数据         |

判断一个字段该放在哪里时，先看它会改变哪些公共行为。负面提示词影响多个供应商的渠道筛选和默认值继承，适合放在统一请求中。NovelAI 的服装参考只影响该协议的图片排序和请求体，留在供应商目录。新增公共字段时，在 PR 中说明哪些入口、渠道和任务记录会用到它。

## 新增供应商

先选一个相近实现对照。普通图片接口可看 [OpenAI](../core/adapters/providers/openai/)，异步轮询可看 [ModelScope](../core/adapters/providers/modelscope/)，参考图与付费限制可看 [NovelAI](../core/adapters/providers/novelai/)。

### 1. 声明和注册

在 [AdapterType](../core/shared/types.py) 添加稳定的协议标识，在 `core/adapters/providers/<type>/` 建立三个文件。

| 文件          | 职责                                                                                   |
| ------------- | -------------------------------------------------------------------------------------- |
| `__init__.py` | 导出 `definition = AdapterDefinition(...)`，提供创建工厂及能力声明。工厂内按需导入实现 |
| `schema.json` | 声明供应商字段、分组、默认值和可覆盖的请求参数                                         |
| `adapter.py`  | 实现协议调用。复杂的图像处理和格式转换可拆到同目录的私有模块                           |

将定义显式加入[注册表](../core/adapters/registry.py)。注册阶段只读取元数据，避免创建 HTTP 会话、请求模型列表或加载用户凭据。已发布的类型标识会写入配置，改显示名称时保持标识稳定。

### 2. 编写表单和请求参数

优先通过 `use` 复用[通用字段](../core/schema/common.json)。以下片段展示配置项与单次请求参数的区别，合入时按实际协议补充地址、认证、模型和能力字段。

```json
{
  "name": "示例图像接口",
  "fields": {
    "name": { "use": "name" },
    "api_keys": { "use": "api_keys" },
    "negative_prompt": {
      "scope": "defaults",
      "type": "text",
      "description": "默认负面提示词",
      "default": ""
    }
  },
  "parameters": {
    "steps": {
      "type": "int",
      "description": "步数",
      "default": 24,
      "min": 1,
      "max": 40,
      "allow_override": true,
      "expose_to_llm": true
    }
  }
}
```

- `fields` 描述供应商设置。基础类型有 `string`、`text`、`int`、`float`、`bool`，复合内容可用 `list`、`object`、`template_list`、`file`、`json`。需要分组时用 `sections`。
- `condition` 根据同层字段的值决定是否启用，多个条件同时满足才生效。避免循环依赖。后端同样要校验类型、范围和选项，不能只依赖页面隐藏控件。
- `scope` 决定字段归属。默认 `adapter` 传给协议，`connection` 由连接层读取，`provider` 用于供应商本身，`defaults` 保存生成默认值。`placement` 决定表单位置，可选 `basic`、`network`、`advanced`（默认）及专用控件 `special`。通用字段继承这些声明。
- `parameters` 描述单次生成参数。`allow_override` 控制用户覆盖，`expose_to_llm` 控制工具暴露。专属键使用 `extra_<目录名>_<参数名>`。通用键和类型限制见[编译器](../core/schema/compiler.py)。
- `negative_prompt` 是独立请求字段。协议支持时在 `fields` 声明默认值，并在适配器中实际下发。不要重复放入 `parameters`。
- 凭据标记为 `secret`，禁止写入非空默认值。复用[密钥处理逻辑](../core/page/secrets.py)，检查编辑、保留和清除三种操作。

### 3. 声明能力与执行限制

通过 [AdapterDefinition](../core/adapters/definition.py) 表达协议能力。用 `describe` 返回模式或模型限制，`SizeConstraints` 声明尺寸边界和步进，`resolve_size` 处理专属尺寸映射，`validate_parameters` 检查参数与输入图片之间的约束。

用 `ExecutionPolicy` 分别控制原地重试、跨渠道切换、模型回退、作为回退目标和重载恢复。策略由适配器声明，供应商配置不再保存策略开关。全局重试和回退设置只在协议允许的范围内生效。对于最多允许一次付费尝试的接口，同时检查五项策略，避免从其他模型回退到该接口。动态参数声明与远端轮询恢复由 `dynamic_parameters`、`resumable_poll` 分别控制。

### 4. 实现一次请求

沿用[基类](../core/adapters/base.py)的调用顺序。

1. `validate_request(request)` 做轻量检查。合法时返回 `None`，失败时返回带原因的 `GenerationResult`。
2. `prepare_request(request)` 在重试循环前准备可复用数据。耗时裁剪、编码和解包通过工作线程执行，用户图片只在本次任务内使用。
3. `generate_once(prepared, runtime)` 执行一次尝试，按当次凭据生成鉴权与签名，解析上游结果。避免自行嵌套提交重试循环。

已取得远端任务 ID 后只查询原任务或下载结果。超时且无法确认是否受理时，阻止自动重发和换渠道。日志可记录任务 ID、阶段和错误分类，避免输出密钥、完整请求体、带签名的下载地址或图片数据。

## 新增公共请求参数

以负面提示词为例，沿着请求经过的各层检查改动。

1. **入口**　命令、控制台、模板、LLM 工具和公共 API 统一解释缺省值、清空值与显式值。`None` 表示继承，`""` 表示清除负面提示词。数值 `0` 和布尔值 `False` 也可能是有效覆盖。
2. **路由**　在[参数解析](../core/routing/parameters.py)中校验并合并默认值。预览、提交、回退和恢复都使用 [RequestRequirements](../core/routing/requirements.py)。控制台从[后端能力聚合](../core/routing/options.py)获取逻辑模型和路由可用的字段。切换渠道时保留用户明确指定的值，重新计算目标渠道的默认值。
3. **持久化**　区分原始请求与实际生效值，检查任务保存、重载恢复、历史查看和再次生成。只保留额度的记录应避免保存提示词等内容。
4. **外部契约**　同步检查[服务实现](../core/api/service.py)、[运行时协议](../service_protocol.py)、[独立类型声明](../contract/image-generation/__init__.pyi)和[公共 API 文档](public-api.md)。核对提交任务与直接取图两个方法，以及任务快照的返回字段。

## 修改设置与迁移

控制台业务设置存放在插件数据目录的 `settings.json`。供应商的 `id` 用于稳定识别实例，`name` 用于展示和渠道引用，`type` 决定协议。重命名沿用原 ID，并核对路由、模板和会话绑定。页面草稿与持久化配置使用同一结构，初始化供应商与选择模型的逻辑集中在 [providers.mjs](../frontend/src/composables/providers.mjs)。

旧格式转换集中在[启动迁移器](../core/migrations/runner.py)。需要改变持久化格式时，为新版本增加明确的迁移步骤，更新对应版本常量，写入前校验并备份，使用[原子写入](../core/shared/atomic.py)。业务代码只读取当前格式。插件发布版本和数据格式版本分别维护。

用全新目录和旧数据副本各启动一次，再次启动确认不会重复迁移。涉及多个文件时还需检查中断后恢复，特别是任务快照、增量和额度记录。备份与回滚步骤见[配置指南](configuration.md#备份与恢复)。

## 开发控制台

控制台使用 Vue 3 和 Vuetify 3。普通供应商配置由 [SchemaForm](../frontend/src/components/schema/SchemaForm.vue) 渲染，请求参数复用 [ParameterFields](../frontend/src/components/schema/ParameterFields.vue)。新增通用控件时同步更新后端编译规则、前端渲染和保存逻辑。OAuth 授权、工作流上传等需要外部操作的交互单独处理。

- 页面运行在沙箱 iframe 中。通过 [api.js](../frontend/src/api.js) 调用 [AstrBotPluginView 桥接层](../frontend/src/bridge.js)，传入可序列化的数据。配置接口默认返回密钥占位符。仅在用户主动查看时按供应商 ID 和占位符取回密钥，离开基础配置后清除明文显示状态。上游协议请求由后端发起。
- 主题色与 AstrBot 主站保持同步。图标从 `@mdi/js` 引入，按[主题配置](../frontend/src/theme/index.js)注册别名，在模板中使用 `icon="$refresh"` 这样的形式。
- 首次安装或锁文件变化后执行 `npm ci`。本地开发可运行 `npm run dev`，桥接、保存和上传仍需在宿主页面验证。

```bash
cd frontend
npm ci
npm run build
cd ..
```

插件安装时不会构建页面。修改前端后，将源码和 [views/dashboard](../views/dashboard/) 产物一起提交，检查入口引用和旧资源删除情况。直接修改构建产物会在下次构建时丢失。

## 提交前检查

按本次改动选择对应检查。

```bash
ruff check core main.py service_protocol.py --select E9,F
git diff --check
git diff --cached --check
git status --short
```

- Python 改动遵循相邻模块的命名、类型标注和异步调用方式。对改动文件运行 `ruff format --check`，避免顺带格式化无关文件。
- 供应商改动核对注册、表单保存重载、密钥保留与清除、合法请求和越界输入。涉及付费提交时，用离线回放确认超时、切换与恢复不会重复下单。
- 前端改动核对构建以及实际页面中的条件显示、切换模型、取消与保存。配置改动核对升级、二次启动和回滚。
- 用户可见行为变化时更新对应使用文档和 [CHANGELOG](../CHANGELOG.md)。发布时同步 [metadata.yaml](../metadata.yaml) 和更新日志的版本号。
- 提交前排除真实配置、凭据、任务副本和生成图片。PR 写明改动目的、影响范围、迁移要求、已验证场景及尚未实测的上游。将独立的功能引入与后续重构分开提交，保留原作者贡献记录。
