# AGENTS.md

chip-to-cluster：AI 算力与 Kubernetes 生态的个人技术研究总结。站点是**自包含单文件 HTML**，
发布在 Cloudflare Workers 静态资源。主要由 AI Agent 编写与维护，kitsnail 决策与把关。

## 命令（改完必须跑）

```bash
npm ci                                  # 首次：安装固定版本的 wrangler
npm test                                # 守卫与构建脚本的测试（tools/test_build.py）
npm run build                           # python3 -I tools/build.py：src/ → public/
npm run check:deploy                    # 构建 + wrangler deploy --dry-run，不上传
python3 -I tools/build.py --out /tmp/x  # 与 public/ 做 diff -r，核对逐字节可复现
python3 -m http.server -d public 8000   # 本地预览
```

## 仓库地图

- `src/<页名>.body.html`：页面正文，**唯一手写的地方**。`src/shared/base.css` 共享样式，
  `src/<页名>.extra.css` 可选。`src/_templates/` 是页型模板，复制后删注释再用。
- `src/_headers`：Cloudflare 响应头规则（安全头与 CSP），构建时原样复制到产物根目录，不是页面。
- `tools/build.py`：构建，含页面登记处 `PAGES`/`BRANCHES`、树规则、描述守卫与自包含守卫；站点地址 `SITE_URL`（og:url 与 sitemap 用，换域名只改这一处）；`sitemap.xml` 由构建从 `PAGES` 生成（非辅助页，登记顺序），不手写；`tools/test_build.py` 是守卫的测试，改守卫先改测试。`wrangler.jsonc`：站点行为。
- `public/`：构建产物，**入库**，由 `npm run build` 生成，**不要手改**。改了 `src/` 或 `tools/` 必须重新构建并把 `public/` 一并提交，CI 会校验一致；Cloudflare 只部署它，不再构建。
- `docs/decisions/`：ADR。`docs/research/`：研究总结，页面论断的依据层，不构建、不发布，用法见「研究总结」一节。
- `scratch/`：本地临时存放区，已 gitignore，不入库、不发布，用法见下节「临时存放区」。
- 入口页 `00-index` 输出为 `index.html`，其余同名输出。部署细节与 dashboard 设置见 `README.md`。

## 站点是一棵树

站点是随产出逐步长成的知识树，不是文章堆叠（[ADR-0007](docs/decisions/0007-site-as-a-growing-tree.md)）。
每页在 `tools/build.py` 的 `PAGES` 里登记**角色、父页、所挂的枝**，违规构建失败（`check_tree`）。

| 角色 | 是什么 | 约束 |
| --- | --- | --- |
| 根 `root` | 入口 `00-index`，站点宗旨 | 全站 1 个 |
| 干 `trunk` | 一个领域的全景页，如 `01-overview` | 父页是根；页名 `NN-<名>` |
| 枝 | 干上的一个决定、缺口或验收关 | 干页正文里的 `id` 锚点，登记在 `BRANCHES`；不要求有独立页 |
| 叶 `leaf` | 一篇独立知识点（概念、选型、手册、速查） | 父页必须是干；应挂在某个枝上；页名 `note-<slug>` |
| 辅助 `aux` | `404`、`notes`（旧链接说明页） | 不入树，无父页 |

## 新增一页

1. 先问：它挂在哪？按顺序找：①挂得上某个枝，写成叶；②挂不上，在干页加一个枝（`BRANCHES` 登记 + 干页加同名 `id`）；
   ③干页也放不下，才开新领域，**先问 kitsnail**；④暂无归处的留在 `scratch/`，不进发布树。
2. 叶默认用 `src/_templates/leaf.body.html`（决策记录 D1 到 D4 才用 `decision`），复制到 `src/note-<slug>.body.html`，删注释再用。
   动笔前先定「中心问题」与「逻辑线」并写进 issue 与研究总结头部（[ADR-0014](docs/decisions/0014-leaf-template-and-narrative-line.md)）；写完自测：只读各节标题，能复述整页论证。
   正文不写 `<main>`：模板统一包一层，每页恰好 1 个 main 地标（守卫检查）。
3. 在 `PAGES` 登记 `Page(标题, 'leaf', '<干页名>', '<枝 id 或 None>', '<一句话：读完能回答什么>')`。
   一句话必填（守卫检查），树在叶名下显示；暂挂不上枝才用 `None`，并在 PR 里说明。
   每个已登记页面都有**描述**，用于 `<meta name="description">` 与 `og:description`：有效值 = `desc or blurb`。
   叶的一句话即描述，不必另写；干、根、辅助页没有一句话，须在 `Page` 的第 6 个字段 `desc` 里写一句（守卫检查，缺则构建失败并报页名）。
   描述写简明的一句，不放具体项目规格与数字。
4. 入口页 `00-index` 的树由 `<!--@tree-->` 占位符在构建时从 `PAGES`/`BRANCHES` 生成，**不要手写**，也没有第二份目录要补
   （[ADR-0008](docs/decisions/0008-notes-catalog-merged-into-tree.md)）。叶页页首回链写 `返回入口`。
5. 站内链接只能指向已登记的页面，带 `#锚点` 的锚点必须存在（`check_links`）。还没写的页不要提前链，
   写出来、登记之后再加链接（[ADR-0009](docs/decisions/0009-no-links-to-unwritten-pages.md)）。
6. 跑上面的命令。

收敛信号（初值）：一个枝下的叶超过 5 篇考虑拆枝，一个领域的叶超过 10 篇考虑拆领域。
旧的编号区间（10–19 决策、20–29 手册等）只是内部写作约定，不决定页面在树上的位置。
页面合并或废弃时保留旧网址（跳转或留页）。

## 临时存放区 `scratch/`

放还没成形的研究：待研究的问题、讨论话题、原始资料、草稿（[ADR-0005](docs/decisions/0005-scratch-area-by-lifecycle.md)）。
按需创建，新克隆里没有它是正常的。

```
scratch/
  inbox.md                    待研究问题与待讨论话题，一行一条：日期 · 问题 · 来源
  topics/<slug>/              在研话题，一题一目录：README.md（一句话问题、状态、去向）、sources/、notes.md
  archive/<yyyy-mm>-<slug>/   已产出或已搁置的话题，整目录搬入
```

- 按生命周期分格，不按主题分类。位置即状态，不另维护索引。
- 决定要做、且写得出完成标准的，开 issue 并删掉 inbox 那一行；issue 才是任务登记处。
- `sources/` 里每份资料的文件头写 URL 与抓取日期。本区**不是出处**，页面论断只引官方或原始来源。
- 话题写成页面后，先把结论与出处提炼进 `docs/research/<slug>.md`，再把剩余整目录搬进 `archive/`。Agent 不自行删除 `archive/`；
  清理由 kitsnail 定，候选用 `find scratch/archive -mindepth 1 -maxdepth 1 -mtime +90` 列出。
- 本区没有版本历史也没有备份；不放凭据。

## 研究总结 `docs/research/`

页面论断的依据层，入库、不构建、不发布（[ADR-0006](docs/decisions/0006-research-summaries-in-docs-research.md)）。
一个话题一个文件 `docs/research/<slug>.md`，`<slug>` 一般取支撑页面的名字（去掉 `note-` 前缀，主线页用页名），但不强制同名，模板见 `docs/research/template.md`。

- 固定四节：问题、结论、论断与出处、官方未述与口径。每条论断标类型：官方文档 / 实测 / 二手。
- 新写页面必须有对应的研究总结；已有页面不强制补，改到哪页补哪页。
- 研究先于页面时，文件头写「支撑页面：暂无」，`<slug>` 取将来的页名；页面写成后改成实际页名。
- 迁移自别处的旧笔记，文件头写明取用日期，并写明迁移时是否重新访问过来源；没访问过就不写「已验证」。
- 页面论断变了，同一个 PR 里同步改研究总结。页面不链接到这里；页面与研究总结的对应以研究总结头部「支撑页面」行为准（取代原「靠同名对应」，见 ADR-0010）；页脚「来源与口径」仍列出处。
- 只写自己的话、出处、取用日期与必要的短摘录，不整页拷贝第三方文档；整页抓取留在 `scratch/`。
- 内容生产遵循 [ADR-0010](docs/decisions/0010-content-pipeline-v2.md)：阶段、「核对」列取值与守卫都在那里，页面只用「支持」的论断；「核对」列留空等于没核对，守卫同样拦截。
- 流水线的脚本都在 `tools/`，只用标准库，行为由 `npm test` 钉住：S1 用 `python3 -I tools/mksource.py <url> <out> [--raw]` 落盘原文，不手抄（同时在旁边落 `.raw` 原始字节、`.head` 响应头、`.ver` 版本证据，见 [ADR-0019](docs/decisions/0019-two-layer-source-archive.md)）；S2 用 `verify_sources.py <topic_dir>`；S3 的输入用 `gen_s3_tables.py <topic_dir> <起>:<止> <out>` 生成，每条带脚本印出的 `#N`，核对者按 `#N` 作答，不让核对者自己数行（数过，会错位），一次不超过 60 条。
- 流水线各阶段用的模型见 [ADR-0017](docs/decisions/0017-pipeline-model-inheritance.md)：按阶段分配模型暂缓（原 [ADR-0015](docs/decisions/0015-pipeline-model-allocation.md) 的 Sonnet 5.5 / Haiku 5.5 分配在当前提供商下不可执行），派子代理时**不指定模型**，继承当前会话模型；S4 页面由子代理起草，主会话不代写；S3 核对者与 S1 起草者各开新会话（同模型下这是主要防线）。
- 派子代理做 S1 时，一个任务只写一个文件、最多约 10 行论断；任务太大会撞输出上限，什么也不写（原 ADR-0015 的 Haiku 5.5 经验，换模型后未复测）。「页面没有」「原文没写」一类的否定论断，写进研究总结前先对落盘原文 grep 确认，核对者的同类结论也复核一次。
- 叶页的结构遵循 [ADR-0014](docs/decisions/0014-leaf-template-and-narrative-line.md)：研究总结头部写「中心问题」「逻辑线」，S3 检查问题清单里每一问至少有一条「支持」的论断。

## 读者

目前读者就是 kitsnail 本人，以“作者冷读能否懂”为检验。

- 背景：互联网加 HPC 十年，熟悉行业常见技术生态；AI 行业三年，有基本了解。HPC、调度、Kubernetes 可直接用，不必解释。
- 薄弱：存储与网络。涉及这两块的术语（RoCE、PFC、PCIe 拓扑、IOMMU、NVMe 等），默认没有底子，在缺口处先认词。
- 障碍：主要是生疏的概念，其次是常见的技术痛点与难点。
- 偏好：简明扼要；不要长篇大论，不要教科书式的生涩表达。

新写或修改 `src/` 下的页面前，先调用用户级技能 `writing-technical-docs`，按它的方法写；
它还规定了何时加图、何时加例子。该技能不在仓库里，调用不到时说明，不要凭印象代替。

## 内容硬规则

- 不得把任何一个具体项目的规格当前提，节点形态一律用参数。
- 具体数字只允许出现在**带来源的实测**里，并写明测量配置。
- 论断范围不超出证据；官方沉默处不补全。逐字引用官方文档须标明来源，二手来源须标注为二手。
- 页型骨架顺序：一句话 → 总图 → 逐格说明 → 页脚「来源与口径」。
- 图为主、文字为辅；认知页零行内证据标记；不放教学外壳。
- 组件名在「缺口」处才出场，绝不在标题里当既成事实。
- **零 `<script>`、零外部资源。** 页面不取任何站外内容；唯一例外是 `<a href="https://…">` 出处链接（[ADR-0016](docs/decisions/0016-footer-source-links.md)、[ADR-0018](docs/decisions/0018-body-source-links.md)）。正文可以就地挂出处链接，但正文的每个站外链接网址都必须同时出现在本页页脚里（正文外链是页脚外链的子集，守卫按完整网址比对）。构建守卫会拒绝违反者，不要绕过它。
- **页脚「来源与口径」附原始资料链接。** 引用官方或原始资料处，链接文字写文档名，冒号后接一句话说明这份资料支撑了正文的什么（只写研究总结里核对为「支持」的内容；不写「某文档 stable 版」这类读者看完无感的套话）；取用日期与版本在列表第一条写一次，版本用官方自己的标记——文档页头（如 NFD 的 v0.20.1）或文档站的版本选择器（如 Kubernetes 文档 v1.37），官方没有版本标记时只写取用日期，不写「当日」这类含糊说法；网址取自研究总结「出处」列，只用 `https://`；页脚是按用途归类的总表（归类名由页面自定）。正文挂出处链接时只在论断的出处处挂一个，链接文字写文档名，不在句中连串铺开，正文外链的网址必须同时在页脚里（ADR-0018）；已有页面改到哪页补哪页。

## 变更流程

1. 一个问题一个 PR，分支基于最新 `origin/main`。文档与代码在同一个 PR 里同步。PR 里 `public/` 的变更来自构建，审查时看 `src/` 与 `tools/` 即可。
2. 提交信息用 Conventional Commits。署名只用 kitsnail 身份，**不加** `Co-Authored-By`、
   `Assisted-by` 或 “Generated with” 之类的行，PR 正文同理。
3. 先复现再修复。PR 正文写动机、范围、验证证据（命令与输出），并标明已验证 / 未验证。
4. 检查全绿后 squash 合并，然后核对：`git diff origin/main <已验证分支>` 无差异、`main` 的生产构建
   success、线上用 `curl --noproxy '*'` 直连核对状态码与大小（本机代理会静默返回空正文）。
5. 检查红了不合并。Cloudflare 构建日志只在 dashboard，请 kitsnail 导出到 `.logs/`（已本地排除）。
6. 需要取舍的决策项，结论落成 `docs/decisions/` 的 ADR（模板见 `template.md`）。已接受的 ADR 不改写，
   被推翻时新增一份并把旧的状态改为 Superseded。动手前先读相关 ADR，别重新讨论已定的事。

## 边界

- **自主**：读、本地构建、起草、在分支上提交、跑检查、开 PR、检查全绿后合并。
- **先问**：仓库可见性与设置、分支保护、凭据；需要取舍的决策项——先给 2 到 3 个方案和推荐，等决定。
- **禁止**：凭据入库、直推 `main` 或强推、绕过构建守卫、编造出处、手改 `public/`。
