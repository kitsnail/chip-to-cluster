# 安全策略

## 本站的安全面

本站是**自包含静态站**：每页是单文件 HTML，CSS 内联，**零 `<script>`、零外链、无后端**。部署形态是 Cloudflare Workers 的静态资源（只配置 assets，没有 Worker 脚本），见 [README](README.md#部署) 与 `wrangler.jsonc`。

这些约束由构建期守卫检查（`tools/build.py`，测试在 `tools/test_build.py`，`npm test` 可跑）。守卫的写法与已知边界以测试文件为准，不是完备的安全审计。

## 可能的安全问题类别

报告时请归入下列某一类（不在这些类别里的问题也欢迎报告）：

- **构建守卫被绕过**：产物中出现 `script`、`iframe`、`on*` 属性、站外或可执行 URL，或能让守卫漏检的写法。
- **部署配置泄露凭据**：仓库、构建产物或文档中出现 token、密码、账号凭据等。
- **内容被篡改**：未经授权的提交、依赖（Wrangler、npm 包）被替换或版本漂移导致产物与审阅内容不一致。
- **站点行为异常**：如 404 兜底、URL 规范化配置导致非预期的内容或跳转被利用。

## 如何报告

请使用 GitHub 的**私密漏洞报告**：仓库页面 **Security → Report a vulnerability**，或直接访问
<https://github.com/kitsnail/chip-to-cluster/security/advisories/new>。

- 报告内容请写明问题类别、复现步骤、影响范围；**不要**在公开 issue 或 PR 里贴出可被利用的细节或凭据。
- 一般的内容错误（事实、出处、表述）不属于安全问题，请按 [CONTRIBUTING](CONTRIBUTING.md) 用勘误表单提交。
- 本站没有公开的安全邮箱或其他私下联系方式；请只通过上述私密漏洞报告渠道联系。

## 响应

本站由个人维护，**不对响应时间或修复时限作承诺**。收到报告后，维护者会在私密报告中与报告人沟通，确认是否属实、如何处理。
