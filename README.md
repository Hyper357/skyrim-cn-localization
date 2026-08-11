# Skyrim MOD 中文本地化规划

这是一个面向 Skyrim SE/AE + MO2 的持续本地化工程模板，目标是把“发现未汉化 MOD → 找到匹配汉化 → 版本核验 → 词典补翻 → DSD/MCM 覆盖 → 备份部署 → 游戏验证 → 随 MOD 更新迁移”变成可重复、可审计的流程。

本仓库不是 Skyrim 游戏本体、MO2 配置包，也不是第三方汉化包的转载仓库。它保存可复用的流程、工具、模板、审计规则和少量示例。实际 MOD、汉化下载包、原始插件、词典原库和备份应留在本机。

## 核心原则

1. **当前版本优先**：先找与原 MOD 当前版本匹配的 WithLight/光中文或其他中文包。
2. **四项版本证据**：同时记录原 MOD 版本、汉化包版本、Nexus mod/file ID 与更新时间；最后用插件或文本 SHA-256 验证。
3. **任何不确定都挂起**：不能因为文件名写着 `1.0`、页面标题相似或“看起来能用”就套用旧包。
4. **词条一致性优先**：WithLight 与光中文是基础词典；ESP-ESM Translator 的 EET/SST 作为专用词典和参考，冲突必须留痕。
5. **优先覆盖而非改原文件**：可用现成汉化包就使用包；自制补翻优先用 DSD 或独立的 loose-file/MCM 覆盖。
6. **ESP/ESM 不直接二进制写回**：Spriggit 只作为隔离读取、翻译和比较工具；中文写回必须经过独立验证。当前经验表明，部分 Spriggit 回写链会丢失中文或变成 `?`。
7. **先备份再应用**：每次 live 文件、MO2 modlist 或覆盖层变化都要有本地备份、集中备份和 SHA-256。
8. **“已翻译”不等于“游戏已验证”**：静态 JSON/文本检查和游戏内显示验证分别记录。
9. **翻译只许改显示文本**：EDID、FormID、VMAD 脚本属性、路径、占位符一律不许动；汉化包必须通过翻译安全性审计（`audit-translation-safety.py`），否则禁止安装——破坏性翻译会导致引用断裂、脚本失效、存档进不去、CTD。

## 快速开始

### 依赖

- Skyrim SE/AE；本机流程以 AE 1.6.1170 + MO2 为例。
- Mod Organizer 2，且知道 MO2 的真实 mods/profile 路径。
- Python 3.10+（仓库工具只使用标准库）。
- Spriggit 0.40（仅在需要处理 ESP 的隔离工作区使用）。
- Dynamic String Distributor（DSD）及其正确的 AE/SKSE 运行环境。
- ESP-ESM Translator：用于现成 EET/SST 词典，不把本机词典原库提交到 Git。

### 检查工程

```powershell
python scripts/validate-project.py
python tools/spriggit_dictionary_translate.py --help
python tools/generate-dsd-from-spriggit.py --help
python tools/generate-dsd-from-sst.py --help
```

### 检测未汉化 MOD

```powershell
python tools/scan-localization.py --mo2 "<你的 MO2 实例目录>" --verify 15 --downloads
```

一次性输出全量未汉化清单（按对话量排序）、lingua 语言验证、downloads 库对照。
增量检测用 `--previous <上次的 scan.csv>`；详见 [本地化扫描流程](docs/localization-scan.md)。

### 每个 MOD 的最小记录

在 `config/version-ledger.example.csv` 的结构基础上建立自己的私有台账，至少记录：

```text
original_mod_id,original_version,translation_mod_id,translation_file_id,
original_plugin_sha256,translation_plugin_sha256,checked_at,decision,notes
```

只有 `decision=matched` 的包才允许进入应用阶段；`outdated`、`unknown`、`manual-review` 一律停留在暂存区。

## 标准工作流

```text
MO2 最近安装/更新排序
        ↓
确定原 MOD 与实际插件/文本文件
        ↓
查找精确版本中文包
        ↓
版本台账 + 文件哈希核验
        ├─ matched → 翻译安全性审计 ← 未通过则禁止安装（EDID/VMAD 被改会 CTD）
        │            ↓
        │        安装/启用汉化包 → 静态检查 → 游戏验证
        └─ 无匹配/过时 → 词典匹配 → DSD/MCM 兜底 → 人工审阅 → 静态检查 → 游戏验证
```

详细规则见：

- [MOD 中文本地化计划：标准执行流程](docs/localization-workflow.md)
- [本地化扫描流程](docs/localization-scan.md)
- [翻译安全性审计](docs/translation-safety.md)
- [版本匹配与防错](docs/version-matching.md)
- [来源选择与词典优先级](docs/source-selection.md)
- [翻译方法选择](docs/translation-methods.md)
- [DSD 设计与生成](docs/dsd.md)
- [MO2 部署与优先级](docs/mo2-deployment.md)
- [备份、验证与回滚](docs/qa-and-backups.md)

## 仓库结构

```text
.
├── README.md
├── config/                 # 可复制的模板，不含本机路径
├── docs/                   # 流程、决策和安全说明
├── examples/               # 少量已验证格式示例，不是完整汉化包
│   ├── dsd/
│   ├── mcm/
│   └── reports/
├── scripts/
│   └── validate-project.py
└── tools/                  # 可复用的翻译、DSD、审计和备份工具
```

## 当前工程样例

仓库内的示例展示了三种常见成果：

- DSD 增量：FDE Aranea、FDE Brelyna、OStim Simple Dialog、E.E.T.。
- MCM/文本 loose-file：Smart Player Voice System、Modern NPC Pathing。
- 报告和模板：版本台账、词典冲突、覆盖审计、批处理 manifest。

示例只用于说明格式和验证方式。正式发布某个 MOD 的完整汉化前，仍须确认原作者/汉化作者的许可和当前版本对应关系。

## DSD 与 ESP 翻译的取舍

| 场景 | 首选 | 原因 |
|---|---|---|
| 已有当前版本汉化包 | 汉化包 | 覆盖范围完整，维护责任清晰 |
| 只缺少少量对话/名称 | DSD | 不改原插件，适合随更新做增量 |
| MCM、Translations、JSON | 独立 loose-file 覆盖 | 不需要改 ESP，易备份和撤回 |
| 大量记录且无 DSD 支持 | 隔离翻译插件 | 只在确认编码、主记录、回读和游戏显示后应用 |
| 长对话或语义冲突较多 | 人工审阅 | 自动词典不应伪装成完整汉化 |

## 已知限制

- DSD 只能覆盖它支持的字段和运行时可见文本，不代表整个 MOD 已汉化。
- 静态检查通过后，仍需启动游戏检查实际 UI、对话、任务目标和 MCM。
- 原 MOD 更新后，旧汉化包可能覆盖不到新增字符串，甚至覆盖错误的旧 FormID；更新必须重新做台账和哈希检查。
- 本工程不自动保存或分发 WithLight/光中文原始词典；请在本机通过 `--dictionary` 或 `--eet-dictionary` 传入。

## 贡献和发布

请先阅读 [贡献规范](docs/contributing.md)。提交时应附：原 MOD 版本、汉化来源和 file ID、哈希、处理方法、静态检查结果，以及是否完成游戏内验证。

`ci/validate.yml` 是可启用的 GitHub Actions 校验模板；在具有 `workflow` 权限的登录状态下，将它复制到 `.github/workflows/` 即可启用自动校验。

## 许可证

代码和流程文档采用 MIT；示例翻译文本、MOD 名称、原作者内容和第三方词典不自动获得再分发许可。请分别遵守原 MOD、汉化作者和词典来源的授权条件。
