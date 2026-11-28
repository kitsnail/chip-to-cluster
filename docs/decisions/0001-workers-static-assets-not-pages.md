# 0001 发布在 Cloudflare Workers 静态资源，而不是 Pages

- 状态：Accepted
- 日期：2026-11-28
- 决策人：kitsnail

## 背景与问题

站点是纯静态的自包含 HTML，需要免费、稳定、可从 Git 仓库自动发布的托管。Cloudflare 提供两条路：Pages 与 Workers 静态资源。

## 备选方案

- Cloudflare Pages
- Cloudflare Workers 静态资源（Git 集成，Workers Builds）

## 决定

选 **Workers 静态资源**。Cloudflare 的 Pages 文档现在对新建站点明确写
「For new static sites and full-stack applications, start with Cloudflare Workers」；
且官方写明「Requests to static assets are free and unlimited」，本站没有 Worker 脚本，
静态请求不计入 Workers 请求额度，成本上不吃亏。

## 后果

- 好处：站点行为（assets 目录、404 兜底、URL 规范化）写在仓库的 `wrangler.jsonc` 里，可审查、可回滚。
- 代价：
  - 构建命令与部署命令只能在 dashboard 设置，`wrangler.jsonc` 写不了，且构建命令没有默认值；漏填会让构建失败（README「部署」一节）。
  - 非生产分支的预览构建运行 `npx wrangler preview`，要求配置里有 `previews` 块（PR #3）。
  - 预览部署**没有应用**自定义 404 页（`/nope` 返回 9 字节的 `Not found`），404 行为只能以生产为准。原因未验证，推测是 `previews` 块不继承 `assets.not_found_handling`。
  - Cloudflare 构建日志只在 dashboard，GitHub 侧读不到。
- 何时重新评估：Cloudflare 调整 Pages 与 Workers 的定位，或本站需要 Pages 独有的能力时。

## 证据

- 官方文档引用见上；README「部署」一节有同样的引用。
- 构建失败与预览差异的实测：PR #2 的构建日志、PR #3、PR #5 的预览 URL 直连。
- 未记录过其他托管方案（如 GitHub Pages）的评估，本 ADR 不对它们下结论。
