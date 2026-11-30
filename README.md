# chip-to-cluster

从芯片到集群：AI 算力与 Kubernetes 生态的个人技术研究总结。线上：<https://chip-to-cluster.kitsnail87.workers.dev>

站点是**自包含单文件 HTML**：CSS 内联，零 `<script>`、零外部资源（唯一例外：https 出处链接，页脚「来源与口径」是总表，正文挂出的站外链接须同时在页脚里，见 ADR-0016、ADR-0018），每页脱离服务器也能直接打开。

## 本地构建

```bash
npm ci                                 # 首次：安装固定版本的 wrangler
npm test                               # 守卫与构建脚本的测试
npm run build                          # src/ → public/
python3 -m http.server -d public 8000  # 预览 http://localhost:8000
```

构建逐字节可复现：不写时间戳，不依赖遍历顺序。`sitemap.xml` 同样由构建从页面登记处 `PAGES` 生成，不手写，不含辅助页。其余命令、仓库地图与写作规则见 [AGENTS.md](AGENTS.md)，
参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 部署

Cloudflare Workers 静态资源，Git 集成，生产分支 `main`。配置分两处，缺一不可：

- **`wrangler.jsonc`**（随代码走）：assets 目录、404 兜底、URL 规范化、预览构建要求的 `previews` 块。每项的缘由写在文件注释里。
- **dashboard → Settings → Build**（Cloudflare 只从这里读，`wrangler.jsonc` 写不了）：

| 设置项 | 值 |
| --- | --- |
| 构建命令 | 留空（不填；Cloudflare 不再构建，只部署入库的 `public/`） |
| 部署命令 | `npx wrangler deploy` |
| 根目录 | 留空（仓库根） |

⚠️ **构建命令必须为空或无操作，`public/` 必须在提交里。** Cloudflare 只部署仓库里已有的 `public/`，
它不在提交中时，wrangler 对着不存在的目录当场退出：

```
✘ ERROR The directory specified by the "assets.directory" field in your
  configuration file does not exist: <checkout>/public
```

`public/` 入库的理由与切换顺序见 [ADR-0012](docs/decisions/0012-commit-public-artifacts.md)。
以上设置以 kitsnail 在 dashboard 的实际设置为准，本文件不核实 dashboard 的当前值。

**版本固定**：Python 版本只写在 `.github/workflows/build.yml`（CI 用），**仓库里不放 `.python-version`、`runtime.txt`**：
Cloudflare 构建镜像会读它们并安装对应版本，而本站已不在 Cloudflare 构建（ADR-0013）。Wrangler 与 npm 由 `package.json` + `package-lock.json` 固定。

**为什么是 Workers 而不是 Pages**：官方文档对新站点写「For new static sites and full-stack applications, start with Cloudflare Workers」；
静态请求「Requests to static assets are free and unlimited」，本站没有 Worker 脚本，不占请求额度。
决策记录见 [ADR-0001](docs/decisions/0001-workers-static-assets-not-pages.md)。

## 构建期守卫

`tools/build.py` 对每页的最终产物检查自包含：禁用 `script`、`iframe` 等标签与 `on*` 属性，
HTML 与 CSS 里的 URL 不得指向站外或可执行地址。违反即构建失败，报页名、行号与原因。
具体写法与已知边界以 `tools/test_build.py` 为准（`npm test`，CI 里也会跑）。
改守卫先改测试，不要绕过它。

**站点图标与安全响应头**：每页 `<head>` 带一个内联 SVG 的 `data:` 图标（靛蓝方块加白点），
浏览器不再请求会 404 的 `/favicon.ico`。`src/_headers` 原样复制到产物根目录，给所有路径加
`nosniff`、`Referrer-Policy`、`X-Frame-Options: DENY` 与 CSP（CSS 内联、图标是 data URI，故允许 `style-src 'unsafe-inline'`、`img-src data:`）。
依据：Cloudflare 官方「Headers」文档（`_headers` 须在 assets 目录、每条规则一行路径加缩进的头、最多 100 条规则、每行 2,000 字符）。

## 许可

内容与构建脚本统一采用 [CC BY 4.0](LICENSE)：可自由转载、改编，须署名 kitsnail 并注明所作修改。
