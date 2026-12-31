# 适配器 V2

## 升级和回滚

1. 停止插件，确认没有仍在上游处理的付费任务。将插件数据目录完整复制到其他位置，保留设置、任务、待写入记录、额度、会话与凭据。
2. 同时更新插件代码和控制台静态资源。首次启动会检查文件版本，将旧版 settings.json、任务等数据升级到 schema_version 2。迁移前的文件副本保存在 migration_backups，请按凭据文件的权限保管。
3. 启动后检查供应商、默认模型、路由及历史。若迁移中断，修正日志指向的问题后再启动。已升级的文件会跳过转换。遇到未知版本、引用歧义或校验错误，请保留原文件排查，避免直接手改版本号。
4. 回滚时停止插件，恢复旧代码和同一时间的完整数据副本。先核对远端任务状态，避免重复扣费。

控制台配置接口和磁盘配置一起切换到 providers 数组。旧版配置写入客户端需要同步更新。每个供应商有稳定的 id、显示名 name、类型 type、开关 enabled、协议配置 config、默认参数 defaults 和模型列表 models。每个模型用 id 标识上游模型，capabilities 存能力，parameters 存参数值。支持动态参数的协议还可用 specs 声明参数。

用户仍可选择逻辑模型或使用“供应商名/模型 ID”固定渠道。通过控制台改名时保留供应商 id，插件据此更新配置与会话引用。任务记录使用 provider_id 标识供应商。密钥占位符仅供原供应商回传，保留占位符可保留原密钥，删除对应条目可清除密钥。

## 负面提示词与高级参数

在控制台绑定模型后，按需启用参数覆盖。关闭负面提示词覆盖会继承默认值，打开后留空会清除默认值。命令中含空格的文本需要加引号。

```text
/生图 [负面="low quality, blurry" steps=24 cfg_scale=6] 山间小屋
/生图 [负面=""] 山间小屋
```

接口调用中，negative_prompt 与 parameters 同级。前者省略或为 null 时继承，空字符串表示清除。后者为参数名到值的对象。显式传入的 0 和 false 会保留。每次选取渠道时重新解析该渠道的默认值。指定非空负面提示词或高级参数后，只有支持该请求的渠道才能执行。严格编辑还需要底图和支持编辑的渠道。

## NovelAI

在图像供应商中选择 NovelAI，填写兼容服务地址和 API Key，确认模型为 nai-diffusion-5-full。参考模式决定带图请求的处理方式。

- precise 支持最多 16 张精准参考图。服装参考从输入末尾计数，数量不能超过输入张数。此模式不接受严格编辑。
- img2img 只接受一张底图，可设置图生图强度并使用严格编辑。两种模式的普通无图请求均使用文生图。
- 默认 28 步。原生宽高按 64 像素步进，最长边 1600 像素，总像素最多 1048576。不支持 GIF。
- 每张图最多提交一次，不自动重试、切换渠道、回退模型或重载重发，也不作为回退目标。超时后请先核对上游记录。

NovelAI 协议实现参考了 [PR #100](https://github.com/Railgun19457/astrbot_plugin_image_generation/pull/100)。画布映射、裁剪、服装参考、标签处理和 ZIP/PNG 解包均位于该适配器目录。

## 添加适配器

1. 在 core/shared/types.py 声明 AdapterType，在 core/adapters/providers 下建立独立目录。用 __init__.py 导出 AdapterDefinition，在 core/adapters/registry.py 显式注册。create 工厂按需导入 adapter.py，避免加载配置时建立网络连接。
2. 在 schema.json 的 fields 中声明配置项。通过 use 引用 core/schema/common.json 中的通用字段。可用类型包括 string、text、int、float、bool、list、object、template_list、file 和 json。通过 condition 声明字段值相等时的显示条件。后端编译声明并校验，前端 SchemaForm 按声明渲染。OAuth 或工作流上传等外部操作需要对应的组件和服务支持。
3. 在顶层 parameters 中声明请求参数。用 allow_override 控制用户覆盖，用 expose_to_llm 控制工具可见性。下面是一个局部示例。

```json
{
  "fields": {
    "name": {"use": "name"},
    "api_keys": {"use": "api_keys"},
    "negative_prompt": {"type": "text", "description": "默认负面提示词", "default": ""}
  },
  "parameters": {
    "steps": {"type": "int", "description": "步数", "min": 1, "max": 28, "default": 28, "allow_override": true, "expose_to_llm": true}
  }
}
```

4. 用 describe 声明模式限制，用 SizeConstraints 和 resolve_size 表达尺寸规则，用 validate_parameters 检查跨字段约束。运行策略由 ExecutionPolicy 限制。动态参数声明与远端轮询恢复可分别启用。
5. 在 adapter.py 实现协议请求。validate_request 做轻量检查，prepare_request 准备请求，generate_once 负责一次发送。将耗时图片处理移到工作线程。鉴权与时效签名按尝试生成。已有远端任务只恢复查询，无法确认是否提交时阻止自动重发。

交付前检查注册表、配置保存与重载、能力预览、请求参数清空、失败恢复和控制台构建。前端改动后在 frontend 目录执行 npm run build，并一并更新 views/dashboard。
