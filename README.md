# chip-to-cluster

从芯片到集群：AI 算力与 Kubernetes 生态的技术文档。

站点为**自包含单文件 HTML**：CSS 内联，零 `<script>`、零外链。每页都能脱离服务器直接打开。

## 目录结构

```
src/                源文件（唯一手写的地方）
  shared/base.css     共享样式
  _templates/         页型模板，复制后删注释再用
  <页名>.body.html    页面正文片段
  <页名>.extra.css    可选，内联在 base.css 之后
tools/build.py      构建脚本：src/ → public/
public/             构建产物（已 gitignore，Cloudflare 的发布目录）
CONTRACT.md         写作契约：口径与章节编号的唯一来源
```

## 本地构建

```bash
python3 -I tools/build.py              # 全部页面 → public/
python3 -I tools/build.py 01-overview  # 只构建指定页面
python3 -I tools/build.py --out /tmp/x # 输出到别处（用于比对可复现性）
python3 -m http.server -d public 8000  # 本地预览 http://localhost:8000
```

构建是**逐字节可复现**的：不写时间戳、不依赖遍历顺序。同样的源永远得到同样的产物。

## 页面命名规则

| 源文件 | 产物 | 说明 |
| --- | --- | --- |
| `src/00-index.body.html` | `public/index.html` | 入口页。**单独映射为 `index.html`** —— 若照原名输出成 `00-index.html`，Cloudflare 在 `/` 找不到 `index.html`，且 `/` 与 `/00-index` 会变成两份重复内容 |
| `src/<页名>.body.html` | `public/<页名>.html` | 其余页面同名输出 |
| `src/404.body.html` | `public/404.html` | 必须存在。Cloudflare 在找不到静态资源和 `404.html` 时，会把请求回落到根 `index.html` 并返回 **200**，坏链会静默「看起来正常」；放了根 `404.html` 就关闭该回落 |

## 部署（Cloudflare Pages）

| 设置项 | 值 |
| --- | --- |
| 构建命令 | `python3 -I tools/build.py` |
| 构建输出目录 | `public` |
| 根目录 | 留空（仓库根） |
| 生产分支 | `main` |

构建镜像 v3（默认）预装 **Python 3.13.3**，本脚本只用标准库，无需任何依赖安装。

## 构建期守卫

`tools/build.py` 会在产物里检查并**拒绝**以下内容，违反即构建失败：

- 任何 `<script`
- 任何外部引用：`href="http…`、`src="http…`、`url(http…`、`@import`

这条守卫是自包含承诺的执行者，不要绕过它。
