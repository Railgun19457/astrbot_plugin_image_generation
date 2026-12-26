# NovelAI V5 兼容接口（基础适配）

在配置页新增 NovelAI 供应商，填入自己获准使用且支持 V5 原生参数、Bearer 密钥及 ZIP/PNG 响应的兼容端点。没有预设提供商地址或密钥。模型默认 `nai-diffusion-5-full`。

本次基础适配支持文生图、普通身份精准参考、适配器级图生图与服装参考字段，输出尺寸按 NovelAI 合法画布解析。供应商设置中的默认参考模式为 `precise`（原有精准参考行为），也可显式选择 `img2img`，让现有入口传入的唯一参考图作为重绘底图，重绘强度随设置写入请求。多图重绘会拒绝而不是任意选择底图，无参考图仍然为文生图。上层按任务指定参考模式及提示词优化仍属于后续增强。不要假设任何第三方服务完全兼容。

由于网络超时无法证明供应商没有计费，本适配器不会在 NAI 请求失败后自动重试或跨模型回退，也不会自动选择 NAI 作为另一模型的回退目标。

验证使用 mock HTTP、合成 PNG 和本地测试，不消耗付费额度。

画质预设按 [NAI V5 官方说明](https://docs.novelai.net/en/image/qualitytags/) 在适配器端追加标签：standard 使用 masterpiece，light 使用 amazing quality，none 不追加；不改写调用方手工标签，不二次开启服务端 qualityToggle。显式 Text: 后缀保留在末尾。HTTP 响应限制 64 MiB，ZIP 中单张 PNG 解压限制 32 MiB，累计解压限制 64 MiB，另检查 PNG 完整性和像素数。
