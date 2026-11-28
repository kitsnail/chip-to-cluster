# chip-to-cluster

从芯片到集群：AI 算力与 Kubernetes 生态的个人技术研究总结。

站点为**自包含单文件 HTML**：CSS 内联，零 `<script>`、零外链。每页都能脱离服务器直接打开。

## 目录结构

```
src/                源文件（唯一手写的地方）
  shared/base.css     共享样式
  _templates/         页型模板，复制后删注释再用
  <页名>.body.html    页面正文片段
  <页名>.extra.css    可选，内联在 base.css 之后
tools/build.py      构建脚本：src/ → public/，含自包含守卫
tools/test_build.py 守卫与构建脚本的测试（`npm test`）
public/             构建产物（已 gitignore，Cloudflare 的发布目录）
wrangler.jsonc      部署配置：assets 目录、404 兜底、URL 规范化
package.json        固定 wrangler 与 npm 版本；`npm run build` / `npm run check:deploy`
.python-version     固定构建所用 Python 版本（Cloudflare 构建镜像与本地都读它）
.editorconfig       编码、换行、缩进约定
CONTRIBUTING.md     参与方式：勘误、讨论、PR 要求
.github/            PR 模板与 issue 表单（勘误、任务或建议）
docs/decisions/     决策记录（ADR）：为什么这样做、备选方案、何时重新评估
AGENTS.md           Agent 入口：命令、章节编号、内容硬规则、变更流程与边界
CLAUDE.md           一行 `@AGENTS.md`，让 Claude Code 读到同一份指令
```

## 本地构建

```bash
python3 -I tools/build.py              # 全部页面 → public/
python3 -I tools/build.py 01-overview  # 只构建指定页面
python3 -I tools/build.py --out /tmp/x # 输出到别处（用于比对可复现性）
python3 -m http.server -d public 8000  # 本地预览 http://localhost:8000
npm ci                                 # 安装固定版本的 wrangler（首次）
npm test                               # 守卫与构建脚本的测试，只用标准库
npm run check:deploy                   # 构建 + wrangler deploy --dry-run，验证部署配置，不上传
```

构建是**逐字节可复现**的：不写时间戳、不依赖遍历顺序。同样的源永远得到同样的产物。

## 页面命名规则

| 源文件 | 产物 | 说明 |
| --- | --- | --- |
| `src/00-index.body.html` | `public/index.html` | 入口页。**单独映射为 `index.html`** —— 若照原名输出成 `00-index.html`，Cloudflare 在 `/` 找不到 `index.html`，且 `/` 与 `/00-index` 会变成两份重复内容 |
| `src/<页名>.body.html` | `public/<页名>.html` | 其余页面同名输出 |
| `src/notes.body.html`、`src/note-<slug>.body.html` | `public/notes.html`、`public/note-<slug>.html` | 知识点区：目录页与各篇。不占编号，网址不带分类，见 [ADR-0004](docs/decisions/0004-notes-area-for-loose-topics.md) |
| `src/404.body.html` | `public/404.html` | 必须存在，且必须由 `wrangler.jsonc` 的 `assets.not_found_handling = "404-page"` 接上。文件在、配置缺，坏链得到的是 `content-length: 0` 的白页（实测）；两者齐了才返回这份页面并保留 **404** 状态码 |

## 部署（Cloudflare Workers，Git 集成）

线上地址：<https://chip-to-cluster.kitsnail87.workers.dev>

**部署配置分两处，缺一不可：**

- **仓库里的 `wrangler.jsonc`** —— assets 目录、404 兜底、URL 规范化。随代码走，可审查、可回滚。
- **dashboard → Settings → Build** —— 构建命令与部署命令。这两项 Cloudflare 只从 dashboard 读，`wrangler.jsonc` 里写不了。

| 设置项 | 值 |
| --- | --- |
| 生产分支 | `main` |
| 构建命令 | `python3 -I tools/build.py` |
| 部署命令 | `npx wrangler deploy` |
| 根目录 | 留空（仓库根） |

**预览构建（非生产分支）**：Workers Builds 默认的预览命令是 `npx wrangler preview`，它要求
`wrangler.jsonc` 里有 `previews` 块（可以为空）。缺了，构建与依赖安装都成功，却在最后一步失败，报
`Your Wrangler configuration is missing a previews block`（2026-11-28 在 PR #2 的构建日志里复现）。
这个块读的是**当前分支**的配置，所以必须先在 `main` 上，之后的分支才带得上。

⚠️ **构建命令不是可选项，漏了必炸。** `public/` 是构建产物、不入库，全新 checkout 里并不存在；构建命令没有默认值。两者相加的结果是 wrangler 对着不存在的 `assets.directory` 当场退出，构建在同一秒内失败：

```
✘ ERROR The directory specified by the "assets.directory" field in your
  configuration file does not exist: <checkout>/public
```

这是复现过的：全新 checkout 直接 `npx wrangler deploy --dry-run` 即得此错；先跑 `python3 -I tools/build.py` 再跑同一条命令，则读出 3 个文件、退出码 0。

**版本固定**：Python 由仓库根的 `.python-version` 固定，Wrangler 与 npm 由 `package.json`
+ `package-lock.json` 固定。Cloudflare 构建镜像的默认版本会定期更新，不固定就会随之漂移，
今天能构建不代表下个月能构建。（据 Cloudflare 官方文档，Workers Builds 读取这些文件；
是否按预期生效以构建日志为准。）本脚本只用标准库，无需 pip 安装。

**为什么不是 Cloudflare Pages**：Pages 文档现在对新建站点明确写「For new static sites and full-stack applications, start with Cloudflare Workers」，本站在 Workers 静态资源上。成本不吃亏——官方原文「Requests to static assets are free and unlimited」，本站没有 Worker 脚本，静态请求不计入 Workers 请求额度。

## 构建期守卫

`tools/build.py` 会对每个页面的最终产物做两层检查，违反即构建失败，报错写明页名、行号与原因：

1. **字面子串**（保守，注释里的也算）：`<script`、`href="http`、`src="http`、`url(http`、`@import`。
2. **按浏览器的理解解析**（标准库 `html.parser`）：
   - 禁用标签：`script`、`iframe`、`frame`、`frameset`、`object`、`embed`、`applet`；任何 `on*` 事件处理属性。
   - 所有 URL 类属性（`href`、`src`、`srcset`、`action`、`poster`、`data` 等）、`ping`、`<meta http-equiv=refresh>`：
     值不得指向站外或可执行的 URL。站内相对路径、`#锚点`、`data:`、`mailto:` 放行；
     无引号、等号两侧空格、协议相对 `//`、大小写、字符引用、制表符、反斜杠这些写法都按浏览器的解析处理。
   - CSS（`base.css`、`extra.css`、`<style>`、行内 `style`）：不得有 `@import`，`url()` 与 `image-set()` 不得指向站外，
     `url()` 里出现 CSS 转义则无法判定去向，同样拒绝。

**已知边界**：CSS 不是完整解析，只查上述三处；站外判定只认 `data:` 与 `mailto:` 两种放行 scheme。

守卫的每一种写法都由 `tools/test_build.py` 钉住（`npm test`，CI 里也会跑）。**改守卫先改测试**；
这条守卫是自包含承诺的执行者，不要绕过它。

## 许可

本仓库的内容与构建脚本统一采用 [CC BY 4.0](LICENSE) 授权：可自由转载、改编，但须署名 kitsnail 并注明所作修改。
