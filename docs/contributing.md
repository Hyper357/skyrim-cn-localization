# 贡献规范

## 新增一个 MOD 的记录

请至少提供：

- 原 MOD 名称、Nexus mod ID、版本和 file ID。
- 汉化来源、汉化 mod/file ID、版本和更新时间。
- 原插件或文本文件 SHA-256。
- **翻译安全性审计结果**：`audit-translation-safety.py` 的输出（`batch-safety.csv`）。
  `CRITICAL`（EDID/VMAD 被改）的包禁止提交为“可安装”。
- 处理方法：正式包、loose-file、DSD、隔离 ESP 或人工。
- 未命中数量、冲突数量和是否完成游戏内验证。
- 如果使用旧汉化作参考，明确写出它不是当前匹配包。

## 提交前检查

```powershell
python scripts/validate-project.py
git diff --check
```

不得提交：本机绝对路径、Nexus token/API key、MO2 整个 profile、原始游戏资产、未授权的第三方完整汉化包、未审阅的批量自动翻译结果。

## 命名

建议使用：

```text
中文短名 — English 官方名 — 【方法/状态】
```

例如：

```text
NPC路径优化汉化 — Modern NPC Pathing — 【汉化·人工】
```
