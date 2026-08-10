# 工具说明

这些工具默认只处理隔离工作区或报告目录；只有 `apply-spriggit-translation.ps1` 和 `fix-dsd-utf8-bom.ps1` 会在明确传入目标后修改文件，而且都会先做备份。

| 工具 | 作用 | 是否修改原插件 |
|---|---|---|
| `stage-localization-batch.py` | 批量 serialize、词典匹配、deserialize 到 staged 目录 | 否 |
| `spriggit_dictionary_translate.py` | 将批准的 JSON/EET 词典应用到 Spriggit YAML 副本 | 否 |
| `generate-dsd-from-spriggit.py` | 从原始/翻译 YAML 生成 DSD JSON | 否 |
| `generate-dsd-from-sst.py` | 将 SSU9 SST 转为 DSD JSON | 否 |
| `audit-dsd-coverage.py` | 只读审计 MO2 有效 DSD 覆盖和重复虚拟路径 | 否 |
| `apply-spriggit-translation.ps1` | 备份、回读验证后应用 staged 插件 | 是，失败自动回滚 |
| `fix-dsd-utf8-bom.ps1` | 对单个 DSD JSON 移除 UTF-8 BOM | 是，先备份 |
| `spriggit-cli.sh` | 为 Spriggit 提供浅层临时目录包装 | 否 |

所有生产命令都应先使用 `--help` 查看参数，并把输出放到一次性的工作目录；不要把输出写回仓库中的 `examples/`。
