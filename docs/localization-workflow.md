# MOD 中文本地化计划：标准执行流程

本文件是本项目的主流程。目标是把“发现未汉化 MOD → 查找当前版本汉化 → 判断文本来源 → 选择安全的翻译载体 → 备份和部署 → 静态检查 → 游戏内验证 → 随 MOD 更新迁移”变成可重复、可审计的工作流。

本项目只保存流程、工具、模板和不含第三方完整汉化包的示例。实际 MOD、汉化下载包、原始词典、MO2 profile 和备份保留在本机。

## 0. 先确定范围和可信度

每次处理前先记录：

- Skyrim 运行版本、SKSE 版本和目标 MO2 profile；
- 原 MOD 的名称、Nexus mod ID、安装文件 ID、安装/更新时间；
- 本次处理的文本来源类型和目标文件；
- 当前处理方法、风险等级和是否允许自动应用。

对 ESP/ESM、PEX、SWF 和 DLL 的修改，默认可信度为“未确认”。只有完成版本、文件和运行时检查后，才可标记为 `verified`。

## 1. 发现最近安装或更新的 MOD

以 MO2 的真实目录和 profile 为准，不以合并后的 `Data` 目录为准：

```text
<MO2 instance>/mods/
<MO2 instance>/profiles/<profile>/
<MO2 instance>/overwrite/
```

按 MO2 安装时间或最近更新时间建立候选清单，然后逐项确认是否真的存在玩家可见文本。纯材质、网格、动画和没有玩家可见字符串的 SKSE 前置，不应被误报为“未汉化”。

建议使用扫描工具生成报告，而不是靠文件夹名称猜测：

```powershell
python tools/scan-localization.py --mo2 "<MO2 实例目录>" --verify 15 --downloads
```

候选清单至少包含：

```text
mod_name, mod_id, installed_file_id, installed_version,
installed_at, text_sources, translation_status, next_action, notes
```

## 2. 第一优先级：寻找当前版本汉化

把下载和查询交给“MOD 更新与下载”流程时，必须以文件级版本匹配为准：

1. 查找 WithLight、光中文、Nexus、GitHub 或作者发布的汉化。
2. 匹配原 MOD 的同一变体、Nexus mod ID 和安装 file ID。
3. 对比原 MOD 版本、汉化包版本、发布时间和文件哈希。
4. 确认汉化包没有把其他变体、旧主文件或旧插件一起覆盖进来。
5. 只有 `matched` 才能进入应用阶段；`outdated`、`unknown` 和 `manual-review` 必须停留在暂存区。

文件名中的 `1.0`、页面标题相同或“看起来能用”都不能证明版本匹配。多主文件、多身形、多语言或多个插件变体必须按 file ID 和实际文件内容匹配。

建议在私有台账中记录：

```text
original_mod_id,original_version,original_file_id,
translation_mod_id,translation_version,translation_file_id,
original_plugin_sha256,translation_plugin_sha256,
checked_at,decision,notes
```

当前版本汉化包通过安全审计后，优先作为独立 MO2 mod 安装在原 MOD 的覆盖优先级上方，不把汉化内容直接写回原 MOD。

## 3. 判断文本来源，再选择翻译方法

不要先决定“全部做 DSD”或“全部做 ESP”。先定位文本实际存在哪里。

| 文本来源 | 识别位置 | 首选方案 | 备用方案 |
|---|---|---|---|
| ESP/ESM 记录 | `FULL`、`DESC`、`INFO`、`NAM1`、消息、法术、任务等记录 | 当前汉化包或 DSD | 隔离 ESP 翻译 |
| MCM 翻译文件 | `Interface/Translations/*.txt` | 直接制作中文 `.txt` | 人工修正键和占位符 |
| MCM/配置 JSON | `MCM/Config/`、mod 专用 JSON | loose-file 覆盖 | 人工审阅 |
| Papyrus 源码 | `.psc` 中的 UI/通知/消息字符串 | 修改源码后重新编译 `.pex` | DTF 或人工覆盖 |
| 已使用翻译键的 Papyrus/UI | `$KEY`、翻译请求或 DTF API | DTF / Skyrim 翻译表 | 增加 provider |
| 没有源码的 Papyrus | 只有 `.pex` | xTranslator/Champollion 路线 | 放弃自动修改，人工处理 |
| SWF 外部翻译键 | Scaleform `$KEY` 或翻译表 | `Translate_CHINESE.txt`、Scaleform Translation Plus Plus NG | DTF |
| SWF 内嵌字符串 | SWF 内没有可用外部 key | JPEXS 修改 SWF | 专用 UI 补丁 |
| DLL 插件文本 | DLL/源码或作者提供的接口 | 官方翻译接口、CommonLibSSE-NG 或 DTF provider | 专用兼容 DLL |

## 4. 词典和术语一致性

词典用于生成候选译文，不等于自动批准译文。建议采用以下决策顺序：

1. 已确认与当前 MOD 版本匹配的正式汉化包；
2. 项目已经人工确认的术语表；
3. WithLight 与光中文汉化中的一致词条；
4. ESP-ESM Translator 的 EET/SST 词典；
5. 旧版汉化，仅作为参考，不能当作版本匹配证据；
6. 自动翻译，仅用于生成候选文本。

WithLight 和光中文发生冲突时，不要静默覆盖。输出冲突报告，选择结果写入项目自己的已确认术语表；原始词典不提交到 GitHub。

必须保留的内容包括：FormID、EDID、路径、脚本属性名、占位符、换行标记、格式控制符、性别/数量变量和标签。只翻译玩家实际看到的显示文本。

## 5. 按文本来源应用翻译

### 5.1 ESP/ESM 记录：DSD 优先

DSD 适合少量记录、对话、消息、名称和任务文本的增量覆盖。它不修改原 ESP，适合 MOD 更新后的临时补翻。

应用前必须检查：

- `form_id`、插件名、记录类型和对话 `index` 正确；
- 原文和译文的占位符、换行和格式标记一致；
- 同一个 `form_id + type + index` 没有重复键；
- 翻译包安装后不会被更高优先级的 DSD 覆盖；
- 当前版本汉化包出现后，临时 DSD 是否应该停用或合并。

生成和审计参见 [DSD 设计与生成](dsd.md)。

### 5.2 MCM `.txt` 和 JSON：独立 loose-file

这类文件不能用 DSD。保留原 key，建立对应语言文件或独立覆盖文件：

```text
Interface/Translations/<mod>_CHINESE.txt
MCM/Config/<ModName>/*.json
```

不要修改文件名、键名、JSON 字段名、占位符或路径。完成后检查编码、JSON 可解析性、中文字符数量以及 MO2 覆盖优先级。

SkyUI 的翻译文件和 MCM 约定可参考 [SkyUI MCM Advanced Features](https://github-wiki-see.page/m/pragasette/skyui/wiki/MCM-Advanced-Features)。

### 5.3 Papyrus：源码、DTF、PEX 备用顺序

#### 有 `.psc` 源码

推荐把面向玩家的字符串改成翻译键，再重新编译：

```papyrus
Debug.Notification("$MY_MOD_NOTIFICATION")
```

如果文本必须由脚本动态组成，保留变量和格式参数，只替换固定显示部分。编译产物放在独立 MO2 覆盖 mod，不直接覆盖原 MOD。

`.pex` 只在游戏启动时重新加载；重新编译后必须退出游戏、重新启动，并使用合适的未激活存档验证。正在使用的脚本实例可能已经写入存档，不能只靠快速读档判断新脚本是否生效。

#### 使用 DTF

DTF 适用于原 mod 已经使用 `$KEY`、Scaleform 翻译请求，或我们能够安全修改脚本让它调用 DTF API 的场景。DTF 的 JSON 配置把 key 交给 Papyrus 或原生 provider；安装框架本身不会自动把任意英文字符串变成中文。

因此，下面这种直接写死的字符串不会因为安装 DTF 就自动翻译：

```papyrus
Debug.Notification("You cannot do that.")
```

此时仍需源码重编译、PEX 备用路线，或针对该 mod 的专用 provider/Hook。DTF 参考：[Dynamic Translation Framework 官方 Wiki](https://github.com/QTR-Modding/DynamicTranslationFrameworkSE/wiki)。

#### 只有 `.pex`，没有源码

可使用 xTranslator 的 Papyrus/PEX 支持和 Champollion 进行反编译、翻译、重新编译。它是备用路线，不进行无上下文的批量英文替换。每个脚本必须检查调用参数、脚本变量、字符串格式和运行时行为。

参考：[xTranslator 官方仓库](https://github.com/MGuffin/xTranslator)。

### 5.4 SWF：先外部翻译，最后改 SWF

处理顺序固定为：

1. 搜索 SWF 是否使用 `$KEY` 或外部翻译表；
2. 尝试 `Translate_CHINESE.txt`、mod 专用翻译文件或 DTF；
3. 在 AE 1.6.1170 环境确认 Scaleform Translation Plus Plus NG 的版本兼容性；
4. 文本确实内嵌时，才使用 JPEXS 查看和修改 SWF。

SWF 改动必须额外检查中文字体字形、文本框宽度、AS2/AS3 字节码、时间轴和 UI 事件。每次只处理一个 UI，进入游戏逐项测试。工具参考：[JPEXS Free Flash Decompiler](https://github.com/jindrapetrik/jpexs-decompiler)；Scaleform 补丁参考：[Scaleform Translation Plus Plus NG](https://www.nexusmods.com/skyrimspecialedition/mods/77359)。

### 5.5 DLL：只处理有接口或明确补丁的文本

如果 DLL 有源码，作者可以使用 CommonLibSSE-NG 的翻译 API，或实现 DTF 的原生 provider。CommonLibSSE-NG 翻译接口参考：[Translation API](https://ng.commonlib.dev/Translation_8h.html)。

闭源 DLL 没有通用且安全的“字符串替换”方案。只有在确认 DLL 的版本、地址、编码和调用路径后，才考虑专用兼容插件；否则记录为 `manual-review` 或 `not-localizable`，不要直接修改 DLL。

## 6. 备份、暂存和应用

所有生成物都先进入暂存区，不直接写入游戏或原 MOD：

```text
<task>/original/       # 原始文件快照
<task>/staged/         # 待应用翻译
<task>/reports/        # 哈希、命中、冲突和审计结果
<task>/backup/         # 应用前备份
```

应用前至少保留：

1. 原文件旁的时间戳 `.bak`；
2. 集中备份目录中的原文件；
3. 原始和结果文件的 SHA-256；
4. 应用清单、处理方法和失败原因。

MO2 中优先建立独立汉化 mod，让覆盖优先级决定启用/停用；不要把批量自动翻译写回原始 MOD。ESP/ESM 不直接手写二进制，使用受控的 Spriggit/xTranslator/xEdit 路线，并做回读比较。

## 7. 静态检查和游戏验证

### 静态检查

应用前必须完成：

- 文件和 JSON 可解析；
- DSD 字段、类型、FormID、插件名和对话 index 正确；
- 中文字符存在且没有异常 `?` 或乱码；
- placeholder、换行、格式标记和变量集合一致；
- EDID、VMAD、路径、脚本属性和 FormID 未被翻译；
- 原始/结果 SHA-256、版本和 file ID 已写入台账；
- `audit-translation-safety.py` 无 `CRITICAL`。

运行仓库检查：

```powershell
python scripts/validate-project.py
git diff --check
```

### 游戏内验证

在 MO2 的目标 profile 中启用独立汉化 mod，重新启动游戏后逐项检查：

- MCM 标题、选项、说明和分页；
- 对话选项、NPC 回应和任务目标；
- 物品、法术、消息、通知和 HUD；
- SWF 菜单、字体和文本框布局；
- 脚本通知、MessageBox 和动态文本；
- 载入目标存档后是否仍能正常运行。

状态要区分记录：

```text
static_status=passed|failed
runtime_status=verified|not-tested|failed
translation_status=matched|partial|machine-assisted|manual-review|not-localizable
```

## 8. MOD 更新后的迁移流程

原 MOD 更新后，不直接复制旧汉化：

1. 重新读取原 MOD 的 file ID、版本和文件哈希；
2. 检查是否有新的 WithLight/光中文或作者汉化；
3. 对比旧版和新版新增、删除、重排的记录与文本文件；
4. 重新运行词典命中、冲突和翻译安全性审计；
5. 保留仍然匹配的 DSD/MCM/脚本翻译，重新确认新增部分；
6. 更新台账和游戏内验证状态；
7. 旧汉化包只留在归档，不再作为当前版本汉化启用。

## 9. 停止条件

遇到以下情况必须停止自动应用并转人工审阅：

- 原 MOD 和汉化包的变体或 file ID 无法确认；
- 词典冲突会改变专名、任务条件或脚本语义；
- DSD 缺少正确的 INFO index 或 FormID；
- Spriggit 回读出现 `?`、字段丢失或中文字节不一致；
- PEX 反编译后无法确认调用参数和脚本结构；
- SWF 重建后字体、布局或交互未通过测试；
- DLL 没有可确认的翻译入口；
- 安全审计出现 `CRITICAL`。

## 10. 每个 MOD 的交付记录

完成一个 MOD 后，报告至少包括：

```text
MOD 名称：
Nexus mod ID / 原文件 ID：
原 MOD 版本和 SHA-256：
汉化来源 / 汉化文件 ID：
文本来源：record | txt | json | papyrus | swf | dll
处理方法：package | dsd | loose-file | dtf | pex | swf-edit | manual
词典来源：
命中数 / 未命中数 / 冲突数：
安全审计：passed | failed
静态验证：passed | failed
游戏验证：verified | not-tested | failed
备份位置：
回滚方式：
备注：
```
