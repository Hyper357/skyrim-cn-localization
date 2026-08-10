# DSD 设计与生成

Dynamic String Distributor 适合把新增中文文本放在独立覆盖 mod 中，避免重写原始插件。

## JSON 记录最小字段

```json
{
  "editor_id": "ExampleTopic",
  "form_id": "0x800|Example.esp",
  "type": "DIAL FULL",
  "original": "Example text",
  "string": "示例文本",
  "status": "TranslationComplete"
}
```

`INFO NAM1` 通常需要正确的 `index`；对话、INFO、DESC、FULL 等类型必须按 DSD 支持的字段映射，不可只因为字符串相同就改变类型。

## 生成流程

### 从 Spriggit YAML

```powershell
python tools/generate-dsd-from-spriggit.py `
  --original-root path/to/original-yaml `
  --translated-root path/to/translated-yaml `
  --output-json out/Example_Chinese_DSD.json `
  --report out/Example_report.csv `
  --master-index 0x800 `
  --plugin Example.esp
```

### 从 SSU9 SST

```powershell
python tools/generate-dsd-from-sst.py `
  --sst path/to/Example.sst `
  --plugin Example.esp `
  --master-index 0x800 `
  --output-json out/Example_Chinese_DSD.json `
  --report out/Example_report.csv
```

## 必做检查

- 每个 `form_id` 的插件名与目标插件一致。
- ESL 插件使用正确的短 FormID；不要把继承自 `Skyrim.esm` 的记录误归到 MOD。
- 原文和译文占位符集合一致。
- 原文的换行、全角/半角格式标记没有丢失。
- `string` 有中文时才标记为中文覆盖。
- 同一 `form_id + type + index` 不重复。
- 现有正式汉化包落地后，正式包应覆盖临时 DSD，或重新生成合并版。

## 运行时边界

仓库里的静态检查不能证明 DSD 已被游戏加载。必须在 MO2 中启用覆盖 mod，启动游戏后检查对应对话、MCM 或任务文本，并将结果记录为 `runtime_status=verified` 或 `not-tested`。
