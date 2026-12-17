# 单次选模、调度与模板

## 从两个模型开始

在「配置 → 图像供应商 → 编辑」选择或添加模型，再展开「模型与调度 → 单模型配置」并添加本地覆盖。别名、标签和快捷指令分别回车确认。完成编辑后点击「保存并热生效」。旧配置无需重建。下面是单个供应商内的配置片段，不是完整导入文件：

```json
{
  "name": "provider_a",
  "available_models": ["example-model-v1", "example-model-v2"],
  "model_profiles": {
    "example-model-v1": {
      "display_name": "插画",
      "aliases": ["动漫", "anime"],
      "shortcut_commands": ["动漫生图"],
      "description": "适合插画、头像",
      "tags": ["插画", "头像"],
      "auto_select": true,
      "priority": 10,
      "text_to_image": true,
      "references": "optional",
      "edit": true,
      "max_refs": 2,
      "aspect_ratios": ["1:1", "16:9"],
      "resolutions": ["1K", "2K"],
      "parameters": {"seed": {"type":"int","default":1,"min":0,"max":100}}
    },
    "example-model-v2": {
      "aliases": ["写实"],
      "tags": ["摄影"],
      "auto_select": true,
      "references": "none"
    }
  }
}
```

- 别名与快捷指令分属两个命名空间，各自忽略大小写；保留 auto、自动和内置命令。名称用汉字、字母、数字、点、短横线、下划线，最长 64 字符。完整标识仍优先。命令由原生图处理器匹配，沿用宿主唤醒前缀；保存和匹配时检查宿主标准命令及命令组。第三方正则、自定义过滤器冲突需管理员核对。
- `enabled`、`selectable` 默认为真，分别控制启用、普通用户主动指定。`references` 为 none / optional / required；最少和最多参考图数为 `min_refs`、`max_refs`，默认 0，最大值 0 表示无额外限制。required 最少 1。编辑与参考图独立判断；需要严格编辑时用 `--edit`。仅声明能力不会让上游接口具备该能力，GIF 还需实际输出设置或模板支持。
- 留空继承。可用 `sizes` 限定按插件换算的原生尺寸，如 `["1024x1024","1024×576"]`。自定义 HTTP 默认就近匹配，OpenAI Images 默认严格校验，详见下文。自定义 HTTP 的 `parameters` 支持 int、number、string、bool，校验默认值、数字范围和 enum；允许 seed、negative_prompt、steps、cfg_scale、sampler、quality、output_format、extra_ 开头的扩展名。用 `{seed}` 等在模板中显式引用。当前使用管理员默认值，不透传任意用户参数。
- 「模型管理」的 `model_routing.auto_route` 与各模型的 `auto_select` 默认均关闭。直接指令 `/生图:自动` 先校验必需能力，再按标签及别名命中数、优先级（默认 0）、当前会话偏好（`prefer_session` 默认开）和配置顺序排序，跳过凭据缺失模型。无匹配就报错，不额外调用 LLM。`show_route` 默认关闭。自然语言继续由当前 LLM 查工具列表、读用途并传 model；这与直接指令的本地匹配不同。
- 显式指定与本地自动选择都会锁定本次任务，不改变默认值，也不跨渠道/模型回退。未指定模型仍按会话和全局策略处理。跨渠道和模型回退时，`--edit` 只允许支持编辑的候选模型，尺寸按候选模型的策略重新计算。对提交状态不明、可能重复扣费的请求优先停止。

## 自定义指令、绑定及实际请求尺寸

- 在「模型管理 → 自定义生图指令」逐个输入名称并回车，如 画图、draw。保存后可用 /画图 夜景、/draw:动漫 森林。沿用原唤醒前缀和权限，保留 /生图。与单模型快捷指令不同，这些名称不锁定模型。
- 「预设与人设」编辑器中可选“绑定生图模型”。选择后点击确定并保存。适用于指令、服务、控制台和 LLM 工具。一次明确选模（含自动及快捷指令）优先；否则取首个有绑定的预设、首个有绑定的人设、会话设置、全局默认，依次判断。失效绑定报错，留空继承。生成页面请选择“跟随模板或默认模型”。
- 自定义 HTTP 与 OpenAI Images 静态图可填原生尺寸列表，默认尺寸从列表选择。未给比例和档位时采用默认或列表首项。nearest 优先比例再比较面积，strict 只接受换算后在列表内的值，fixed 使用固定的默认尺寸。旧分辨率栏里的像素对按原生尺寸读取。比例、档位本身仍按模型声明校验。
- 明确像素写在提示词末尾、数量之前，例如 /画图 夜景 1216x832 2。显式指定像素不静默改尺寸，必须符合原生列表及固定策略。自定义 HTTP 模板需要引用 {size} 或 {width}、{height}。任务详情显示请求尺寸，不保证供应商最终输出像素相同。
- 编辑供应商时可直接点顶部「保存并热生效」，也可先点「完成编辑」写入草稿。切换配置小节会先校验并写入草稿，不会自动持久化。

## 调度

| 供应商字段 | 默认 | 行为 |
| --- | --- | --- |
| schedule_group | 空 | 空时按供应商隔离。同组取最大间隔和最小非零并发、在途上限 |
| min_interval_ms | 0 | 同组提交间隔，单调时钟；0 不额外等待 |
| max_requests | 0 | 同组额外并发上限；仍受全局限制 |
| max_inflight | 0 | 自定义异步 HTTP 的在途上限；0 不额外限制 |
| timeout | 0 | 原有单次请求超时；0 继承全局 |
| task_timeout | 0 | 异步总超时秒数，0 使用 600；同步未设置时只用单次超时 |
| retry_policy | legacy | legacy 沿用旧的最大尝试次数及 0 继承；inherit 强制继承；disabled 只发一次；custom 自定义 |
| retry_count | 0 | custom 首次之外额外重试 0–20 次 |
| retry_backoff_ms | 1000 | 自定义退避基数；自定义 HTTP 指数退避并考虑 Retry-After |

普通适配器在 legacy 策略下遇到 HTTP 429 时仍按原配置重试并轮换密钥，耗尽后可按路由规则回退；如已明确将 429 设为不可重试，则跳过重试。自定义 HTTP 的提交和轮询策略见[专用说明](custom-http.md)。

原来的多图任务按一张一个子请求拆分。完整任务仍占用全局队列 worker。自定义 HTTP 逐个网络请求申请并发许可，轮询睡眠不占 HTTP 许可；专用适配器按一次适配器尝试计。调度仅限当前插件实例。未确认结束的异步任务在该实例内保守占用在途名额；达到上限会停止新提交。请先在服务端核对再重载，重载不是远端取消，未完成的历史额度并非分布式锁。

## 刷新模型

沿用手工选择和内置模型列表查询。为 HTTP 服务填写 `discovery_json`，再点击拉取；只使用已确认的模型列表地址，查询是否计费由服务端决定。

```json
{
  "method":"GET", "endpoint":"/v1/models",
  "headers":{"Authorization":"Bearer {api_key}"},
  "list_path":"data", "id_path":"id", "name_path":"name",
  "description_path":"description",
  "fields":{"enabled":"online","gif":"capabilities.gif","references":"refs.mode","max_refs":"refs.max"}
}
```

支持同源 GET/POST、静态 query/body、点号字段路径。模型能力还可映射 text_to_image、edit、min_refs、aspect_ratios、resolutions。远端名称和描述仅在控制台展示。手工配置优先于映射值，其次是供应商配置。拉取后需完成编辑并保存，成功快照写入 model_cache、cache_time；失败保留旧值。新模型需手动勾选；可打开 track_availability 标记曾发现后消失的模型，恢复时沿用原别名。手动 enabled 覆盖优先。没有定时任务。

## 本地模板

「图像供应商 → 通用模板」内置同步 JSON、异步任务、参考图编辑、模型发现、OpenAI Images 五个虚构示例。版本 1 文件为 `{"template_version":1,"provider":{...}}`，完整示例见[自定义 HTTP](custom-http.md)。支持文件或粘贴 JSON；预览后导入草稿，同名需确认整项覆盖，**原凭据也会清除**。导入和保存不触发生图。请在使用前审阅请求目标及所有阶段，不要在模板中填写真实凭据。

导出采用白名单重建通用骨架，只保留部分协议开关和已知安全占位符组合。地址、名称、私有请求体、嵌套头、模型及账号等会丢弃或换成示例。它不是可逆的配置备份；迁移时请另行安全备份插件数据目录。
