# CI 模板

`validate.yml` 是可直接放入 `.github/workflows/` 的 GitHub Actions 配置。当前仓库初始化时使用的 GitHub OAuth token 没有 `workflow` scope，因此先把它作为普通模板保存，避免伪造“CI 已启用”。

启用方法：

1. 为 GitHub CLI 登录增加 `workflow` scope。
2. 将 `ci/validate.yml` 复制到 `.github/workflows/validate.yml`。
3. 提交并推送后确认 Actions 首次运行通过。
