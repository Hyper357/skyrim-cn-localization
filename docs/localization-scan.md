# 本地化扫描流程（scan-localization.py）

`tools/scan-localization.py` 把“检测哪些 MOD 没有汉化”做成可重跑、可审计的只读流程。
对 MO2 加载顺序中**每一个启用插件**检查四层汉化来源，并输出标准化 CSV。

## 四层检测来源

1. **插件自身文本**：esp/esm/esl 内的文本记录（FULL/NAME/DESC/NAM1/TEXT/ITXT…）是否含中文。
2. **Strings 文件**：localized 插件（主游戏、CC、USCCCP）的 `Interface/Strings/*_english|chinese.STRINGS` 是否被替换为中文（与光照体系的官方覆盖方式）。
3. **DSD 覆盖**：`SKSE/Plugins/DynamicStringDistributor/<插件>/`（目录或文件形式）的 JSON 条目数。
4. **非插件文本证据**：MCM 配置、Interface/Translations、PrismaUI 等路径下含中文的文件（作为“可能已汉化”提示，不影响主判定）。

## 分类状态

| 状态 | 含义 | 处理建议 |
|---|---|---|
| `localized-ok` | esp 文本 ≥50% 为中文 | 无需处理 |
| `strings-ok` | localized 插件有中文 Strings 覆盖 | 无需处理 |
| `dsd-only` | esp 为英文，但有 DSD 覆盖（覆盖深度看 `dsd_entries`） | 检查覆盖是否完整 |
| `partial` | esp 有少量中文（<50%） | **需要补翻**（DSD/词典/人工） |
| `untranslated` | 有英文文本，无任何中文来源 | **需要汉化**（优先清单） |
| `no-text` | 无文本字段 | 无需处理 |
| `not-found` | 插件文件不在任何启用 mod 或 Data（可能被禁用/在 BSA） | 排查 |

## 用法

```powershell
# 全量扫描（必需参数 --mo2）
python tools/scan-localization.py --mo2 "<MO2_DIR>" --output out/localization-scan

# 增量对比：对准“最近安装/最近汉化”
python tools/scan-localization.py --mo2 "<MO2_DIR>" `
  --previous out/localization-scan/scan.csv --output out/localization-scan

# lingua 语言置信度抽验（可选依赖）
pip install lingua-language-detector
python tools/scan-localization.py --mo2 "<MO2_DIR>" --verify 15 --output out/localization-scan

# downloads 库对照：找出“已下载但未安装”的汉化包
python tools/scan-localization.py --mo2 "<MO2_DIR>" --downloads --output out/localization-scan
```

参数：`--profile`（默认 Default）、`--threshold`（CJK 绝对数，默认 10）、
`--ratio`（localized-ok 的最小中文占比，默认 0.50）、`--output`（默认 `./localization-scan`）。

## 输出

- `scan.csv` — 全部插件的状态、文本量、对话权重、覆盖来源。
- `untranslated.csv` — 未汉化清单（按对话权重排序，对话/任务类优先）。
- `summary.json` — 分类统计与生成时间。
- `incremental-*.csv` — `--previous` 时的新增/新未汉化/新汉化/状态变化。
- `verify.csv` — `--verify` 的 lingua 判定与期望是否一致。
- `downloaded-not-installed.csv` — `--downloads` 时 downloads 库中匹配到未汉化 mod 的 CHS 包。

## 阈值语义（重要）

- `localized-ok` 同时要求 **CJK > threshold** 且 **中文占比 ≥ ratio**。
  占比判定避免了“只有十几个中文字符的英文 MOD”被误判为已汉化
  （实测该盲区会把 Audio Overhaul 0.8%、SeranaDialogAddon 0.1% 之类的插件误归为已汉化）。
- `partial` 是占比不足但确有中文的插件——它们是补翻工作的主要对象。
- DSD/strings 覆盖优先于 esp 文本判定：esp 全英文但有完整 DSD 覆盖的插件归为 `dsd-only`，
  不应被视为“未汉化”。

## 与流程的关系

本工具输出 → `untranslated.csv`（按对话量排序）→ 逐项走版本台账
（`config/version-ledger.example.csv`）→ 查 Nexus 匹配汉化 → 下载/安装 →
下次扫描时 `--previous` 增量会显示 `now-localized`，形成闭环。
