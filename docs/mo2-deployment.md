# MO2 部署与优先级

## 正确视图

MO2 的 `mods` 和 profile 才是实际启用视图：

- `mods/<mod-name>/`：独立 mod 文件。
- `profiles/<profile>/modlist.txt`：左窗格优先级；第一行优先级最高。
- `profiles/<profile>/plugins.txt`：右窗格插件启用状态。
- `overwrite/`：运行时写入的最高优先级输出，应审查后迁移为独立 mod。

不要把普通的 `Data/` 当作 MO2 的完整虚拟 Data；它只代表游戏根目录中的实体文件。

## 推荐安装方式

每一批自制内容都建立独立的 MO2 mod，例如：

```text
中文本地化计划 — DSD 自制增量覆盖
智能玩家语音系统汉化 — Smart Player Voice System — 【汉化·人工】
NPC路径优化汉化 — Modern NPC Pathing — 【汉化·人工】
```

覆盖 mod 放在原 MOD 上方。不要覆盖原 MOD 文件夹，不要把多个来源的翻译混在同一目录里。

## 应用前检查

1. 关闭游戏和相关编辑器。
2. 备份目标 mod 文件、`modlist.txt` 和已有覆盖文件。
3. 检查源文件是否已经被其他汉化 mod 提供。
4. 检查新覆盖是否会遮蔽更高优先级的正式汉化。
5. 只启用当前版本匹配的包或人工确认的 fallback。
6. 启动游戏做最小验证。

## 正式包替换临时覆盖

找到正式汉化包后，应把临时 DSD/人工覆盖标记为 superseded，并在备份后停用它。不要让旧 fallback 和正式包长期并行竞争同一个路径。
