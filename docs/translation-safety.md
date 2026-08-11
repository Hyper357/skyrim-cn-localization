# 翻译安全性审计（audit-translation-safety.py）

**翻译做得好不好，不只是“看不看得懂”，而是“游戏还能不能启动、存档还能不能加载”。**
本工具把“该汉化的才汉化”变成机器可检查的规则。

## 为什么翻译会 CTD / 进不去游戏

| 被翻译的东西 | 引擎后果 | 表现 |
|---|---|---|
| **EditorID（EDID）** | 其他插件/补丁/SPID/KID/DSD/SkyPatcher 用 EditorID 定位记录；改了 = 全部指向落空 | 物品消失、补丁失效、**加载存档时引用断裂 CTD** |
| **VMAD 脚本属性** | 脚本注册名（ModEvent、动画事件字符串、UI 菜单名）不匹配 → 事件永不触发或找不到函数 | 功能静默失效，**部分情况直接 CTD** |
| **FormID / 记录结构 / 主记录** | 存档中引用旧 FormID，加载时找不到记录 | **存档进不去，进游戏即崩** |
| **占位符 / 格式串（%s %d \n）** | UI 解析失败 | 菜单错乱、**Scaleform 崩溃** |
| **声音/模型/纹理路径** | 资源加载失败 | 无声/无模型（一般不致 CTD，但属损坏） |
| **条件表达式里的字符串** | 条件永不成立 | 对话/任务卡死 |

**规则：只允许改“玩家可见的显示文本”子记录**（FULL、NAME、DESC、NAM1、TEXT、ITXT、
TNAM、NNAM、CNAM、ATXT）。其余一律不许动。

## 用法

```powershell
# 1) 差异审计：原版 esp vs 汉化 esp（装包前必做）
python tools/audit-translation-safety.py `
  --original "原版\Mod.esp" --translated "汉化包\Mod.esp" --output out/audit

# 2) 批量审计：一个目录里所有汉化压缩包 vs 已安装原版（推荐，装包前跑）
python tools/audit-translation-safety.py `
  --mo2 "<MO2实例>" --batch-dir "待装汉化包目录" --output out/audit `
  --7z "<7Z_EXE>"   # 7-Zip 不在 PATH 时指定

# 3) 全加载顺序扫描：检查已安装插件里有没有 EDID/VMAD 被塞中文（无需原版）
python tools/audit-translation-safety.py --mo2 "<MO2实例>" --output out/audit
```

## 判定级别

| 级别 | 含义 | 处置 |
|---|---|---|
| `CRITICAL` | EDID/VMAD 被改（或含中文） | **禁止安装**；报告到台账 `decision=manual-review` 并注明原因 |
| `WARN` | 非文本子记录变化、占位符漂移、二进制 NAME 变化 | 人工确认；多数情况也应拒绝 |
| `PASS` / `clean` | 只改了显示文本 | 可进入安装流程 |
| `SKIP` | 目标插件已汉化（装过了） | 无需重复审计 |
| `INFO` | 仅覆盖记录（CHS esp 常见，正常） | 不阻塞 |

输出：`safety-issues.csv`（差异模式）或 `batch-safety.csv`（批量模式）。

## 工程规则（写入流程）

1. **装任何汉化包之前**：批量审计该包（模式 2）。`FAIL` 的包不进 MO2。
2. **定期**：跑模式 3 全加载顺序扫描，防止“已经装上但没被发现”的破坏性汉化。
3. **发现 CRITICAL**：立即停用该汉化 mod，回滚原 esp（不要用 `git checkout` 代替游戏文件回滚），
   在版本台账记录 `decision=manual-review` + 安全审计结果。
4. 翻译文本时：**占位符、换行标记、格式串原样保留**；EDID/FormID/脚本名永不翻译；
   MCM/Translations 等运行时文本同样检查占位符。
5. 提交任何汉化成果到本工程前，附上审计输出文件（`batch-safety.csv`），
   与版本台账、哈希一起归档。

## 实测记录（本机环境）

- Once We Were Here CHS：199 条记录 EDID 100% 一致，0 CRITICAL —— 通过。
- 全加载顺序扫描（1896 插件）：0 个 EDID/VMAD 含中文 —— 无已装破坏性汉化。
- 检测器自检：构造“EDID 含中文”的坏 esp，`audit` 正确报 `EDID-changed`（CRITICAL）。
