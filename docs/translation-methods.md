# 翻译方法选择

完整的“发现 → 版本匹配 → 文本来源判断 → 应用 → 验证 → 更新迁移”流程见[MOD 中文本地化计划：标准执行流程](localization-workflow.md)。本页只保留各翻译载体的快速选择。

## 方法 A：安装匹配的正式汉化包

适用于完整、当前版本的中文包。应由 MO2/Nexus 下载流程取得，安装后单独建立汉化 mod，放在原 MOD 的覆盖优先级上方，并记录来源和 file ID。

## 方法 B：MCM/Translations/JSON loose-file 覆盖

适用于：

- `Interface/Translations/*.txt`
- `MCM/Config/*/*.json`
- 其他由 MOD 直接读取的文本资源

优点是无插件写回风险，容易独立启用、停用和更新。必须保留原键名、占位符、换行标记、格式字符串和编码。

## 方法 C：DSD 增量覆盖

适用于少量可见字段、对话选项、名称和任务文本。DSD 文件按插件目录组织，不能直接修改原 ESP。生成后执行 JSON、CJK、FormID、类型和重复键检查。

## 方法 D：隔离 ESP 翻译

只在大量记录无法由 DSD 或 loose-file 覆盖时使用：

1. 复制原插件到隔离工作区。
2. Spriggit serialize，保存原始快照和哈希。
3. 词典处理 YAML，保留未命中报告。
4. deserialize 到新的 staged 文件，而不是直接覆盖原插件。
5. 对 staged 插件做独立回读和原始字节 CJK 检查。
6. 通过备份脚本应用；失败自动恢复。

如果 Spriggit 回读显示中文但原始插件字节没有 CJK、出现 `?` 或字段丢失，则停止该路径，改用 xTranslator/xEdit 的安全写回链或 DSD。

## 自动翻译的边界

自动词典只负责候选生成和一致性复用，不负责替代人工审校。长对白、任务条件、双关、性别/数量变化、脚本占位符和 lore 专名至少抽样人工检查。

## Papyrus、SWF 和 DLL 的边界

- Papyrus 有源码时，优先修改 `.psc` 后重新编译；只有 `.pex` 时才使用 xTranslator/Champollion 备用路线。
- Dynamic Translation Framework 适用于 `$KEY`、翻译请求或已接入 provider 的脚本，不会自动扫描任意写死的 `Debug.Notification("English")`。
- SWF 先使用外部翻译表、Scaleform Translation Plus Plus NG 或 DTF，最后才用 JPEXS 重建 SWF。
- DLL 必须有作者提供的翻译入口、源码级 CommonLibSSE-NG 支持或专用兼容插件；闭源 DLL 不做通用二进制字符串替换。
