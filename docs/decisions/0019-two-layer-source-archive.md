# 0019 取证分两层：原始层存 HTTP 原始字节与抓取元数据，派生层收窄到正文区块

- 状态：Accepted（第一步随 #142 落地；第二步去噪另开 PR）
- 日期：2026-12-01
- 决策人：kitsnail

## 背景与问题

S1 落盘原文（`tools/mksource.py`）把 HTML 直接转成纯文本就落盘，`sha256` 只覆盖转换后的正文字节
（`render_source()`：`body = text.encode()` 之后才取哈希）。由此两个洞：

1. **证明不了文本来自哪份页面**。哈希是对派生结果取的，原始响应字节、HTTP 状态、响应头都没留。
   上游改版后无法判断是页面变了还是我们的转换规则变了。
2. **落盘文本里混着导航**。实测 6 个 kubernetes.io 页面，现有输出字节数是 trafilatura 的 1.7~5.9 倍，
   多出来的是页头、语言列表、侧边栏；7 个只出现在导航里的词命中 5 个。
   噪声直接抬高 S2 摘录误命中的概率，也让 S3 核对者读到无关内容。

不解决的话，「证据先于结论」只做到了「有一份文本」，做不到「这份文本确实是那天那个页面」。

## 备选方案

**原始层**

- A1：WARC（warcio）。LoC Recommended Formats Statement 把 WARC 列为 Preferred；元数据 schema 现成。
  但规范自述目标是「一个文件装极大量对象」，重复抓取机制（revisit）我们用不上；两个 digest 字段都是
  `optional` 且不指定算法，不构成额外的完整性保证；LoC FDD 自己把「User access depends on large-scale
  indexing of a corpus」列为 external dependency，产物不再是 grep 得动的裸文件。
- A2：**原始 HTTP 响应字节 + 元数据头（URL、抓取时刻、HTTP 状态、响应头、原始 sha256）**，字段名按
  WARC 语义取。零依赖、裸文件、与现有 `split_source()` 的「键: 值 + `---`」格式同构。**选此方案。**
- A3：BagIt（RFC 8493 / bagit-python）。CC0、零运行期依赖、单文件可内嵌，校验语义（complete/valid）明确。
  但它只管「目录 + 校验和清单」，不管抓取，解决不了「留住 HTTP 状态与响应头」这个核心问题。
- A4：ArchiveBox。Django 6 + 39 个运行期依赖 + Chrome + npm 工具链，面向持续运营的归档服务，
  对单页取证过重。

**去噪层**

- B1：引入 trafilatura。输出最干净，但**实测在 6 页中有 5 页把 `Feature state: … since Kubernetes vX.Y`
  整块丢光**（0 次 vs 4~10 次），而这是本仓库页脚写版本口径的主要证据；pv 页还出现跨元素粘连，
  把三条列表项揉成 `Retain reclaim policy.claimRef entry from PV specs`，正文语义被改坏。
  官方文档中**未找到**任何输出确定性/跨版本稳定性承诺，且 2026 年 6–11 月连发 2.1.0→2.4.0。
- B2：**只用标准库，把 HTML 收窄到 `<main>`（无则 `<article>`，再无则退回全文），并在收窄区内丢掉
  nav / aside / footer / header / form / button / dialog。**实测体积已接近 trafilatura（+3%~+18%），
  导航零残留，代码块（`<pre>`、`apiVersion`）与表格内容 100% 保留，版本标记全部留下。**选此方案。**

## 决定

分两步走，两步各一个 PR。

**第一步：加原始层（不改去噪规则，不动任何已有论断）**

1. `mksource.py` 同时落两份：`sources/<name>.txt.raw`（HTTP 响应原始字节，原样，不解码不改行）与
   `sources/<name>.txt`（派生文本，内容与今天一致）。
2. 派生文本的头部加四个字段，并加格式版本：

   ```
   URL: https://…
   抓取日期: 2026-12-01
   sha256: <派生正文字节的 sha256>        # 口径不变，S2 继续用它
   格式: 2
   HTTP状态: 200
   原始sha256: <raw 文件字节的 sha256>
   去噪: full/1                           # 第一步仍是现状规则，第二步才改成 main-scope/1
   ```

   `格式: 2` 是分流开关：`verify_sources.py` 见到它才校验新字段，缺省按 v1 处理。
   **已实测**：现有 `split_source()`/`check_source()` 对多出的头字段零报错，新格式文件在旧校验器下也能过。
3. 响应头单独落 `sources/<name>.txt.head`（`curl -D`），不塞进正文，免得污染 S2 的摘录比对。
4. 另落 `sources/<name>.txt.ver`：**在收窄之前**对整份 HTML 扫版本证据（`<title>`、`<meta>` 里
   name/property 含 version/generator 的 content、文字形如 `v1.37` 的 `<a>`/`<option>` 及其 href、
   正文中「since/for … vX.Y」的短句）。这一步必须在原始层做，因为去噪会把版本选择器连同导航一起丢掉。

**第二步：改去噪（单独 PR，在第一步合并后）**

5. 采用 B2，`去噪: main-scope/1`。规则与版本号写进 `mksource.py` 文档串，改规则必须同步改版本号与测试。
6. **旧文件不回改、不重抓。** 已入库的 `docs/research/` 里有 1052 处 `sha256 <12 位>` 与 1791 处 `Lxxx`
   行号引用（22 个文件），换去噪规则会让它们全部失效。旧话题保持 v1；只有当某页论断要改、需要回查时，
   才按 v2 重抓那一个话题，并在同一个 PR 里同步改研究总结。
7. `verify_sources.py` 增两条检查，先改测试：`格式: 2` 时必须有 `HTTP状态: 200`、`原始sha256` 为 64 位十六进制；
   有同名 `.raw` 时校验其字节哈希等于 `原始sha256`。

## 后果

- 好处
  - 哈希能回答「这份文本来自哪份原始字节」：`原始sha256` 钉住响应，`去噪` 钉住转换规则，两者加起来可复现。
  - HTTP 状态与响应头留痕，上游改版时能分清是页面变了还是我们的规则变了。
  - 版本证据不再依赖「别去噪」：单独一份 `.ver`，去噪多狠都不丢。
  - 去噪后 S3 核对者读到的几乎全是正文，摘录误命中概率下降；仍然零依赖、纯标准库，与 `tools/` 的约定一致。
  - 字段名按 WARC 语义取，将来若要满足 LoC Preferred，用 warcio 批量转换即可，不必回头补信息。
- 代价
  - **放弃 LoC Preferred 这块背书**，产物是自定义格式，别的工具不认。这是本决定最实的一笔代价。
  - 本地磁盘占用上升：126 份原文按实测 k8s 页 549 KB 算约 67 MB（gz 后 7.3 MB）。仓库体积不受影响
    （`scratch/` 在 `.gitignore`，`git ls-files scratch` = 0）。
  - 新旧两种格式并存一段时间，`verify_sources.py` 要维护两条路径。
  - `<main>`/`<article>` 都没有的站点退回全文（实测 RFC Editor、NFD 文档站就是这样），这两类页面不会变好。
  - 版本选择器的识别是启发式：RFC 页面的章节号 `1.1`、`2.2.4` 会被误认成版本（实测 62 条误报，
    过滤掉 `href` 以 `#` 开头的锚点后降为 0）；NVIDIA 与 NFD 文档站的版本切换由 JS 渲染，扫不到，
    只能退回 `<title>`/`<meta>`/正文自称。
- 何时重新评估
  - 下一次需要跨版本核对（同一页 v1.37 与 v1.38 对比）时，回查 `.ver` 是否真的够用。
  - 若出现第二个像 `Feature state` 那样「只在特定标记里、又被去噪规则误伤」的证据类型，回炉改 B2 的 DROP 清单。
  - 若本仓库开始做同一 URL 的周期性重抓（S6 复查放量），WARC 的 revisit 机制才重新有意义，届时重评 A1。

## 已定的取舍（#142，按推荐）

1. `.raw` 不压缩，便于 grep；126 页约 67 MB，本地磁盘不是瓶颈。
2. 旧原文补抓 `.raw`/`.head`/`.ver`（`mksource.py --sidecar-only`），不改 `.txt`，不影响既有行号与 sha256 引用。
   补抓时若新抓正文的 sha256 与旧文不同，工具会提示页面可能已改版。
3. `去噪` 版本号暂不进守卫，第二步落地后再看。
4. `.ver` 的正文自称限 6 条。
5. `Last-Modified`、`ETag` 留在 `.head`，不提为头部一等字段（并非所有站点都给）。
6. 附属文件命名为 `<原文文件名>.raw`/`.head`/`.ver`（追加后缀），`verify_sources.py` 按后缀跳过，不当原文检查。

## 证据

已验证（本机，2026-12-01，原型与对照数据在 `scratch/spike-research/`）：

- 原型 B（`proto_b.py`）在 6 份 kubernetes.io 原文上两次运行逐字节一致；全部命中 `root=main`。
- 体积与保真对照（`compare.txt`，B / trafilatura / 现状，单位字节）：
  pods 22251 / 18880 / 47328；service 40519 / 38600 / 65848；kubectl-ref 23913 / 23086 / 49152；
  pv 43786 / 39179 / 69659；priority 22485 / 19798 / 47859；gang 6469 / 5325 / 31328。
- `apiVersion` 出现次数三者完全相同（3/10/3/13/4/0），`custom-columns` 表格内容三者均为 10 次，代码块与表格未丢。
- `Feature state` 出现次数 B/T/现状：pods 4/0/4、service 7/0/7、pv 10/1/10、priority 6/0/6、gang 2/0/2。
- trafilatura 在 pv 页把多条列表项揉成 `Retain reclaim policy.claimRef entry from PV specs, so as new PVC can bind to it.`，
  在 kubectl-ref 页把正文与代码块粘成 `kubectl version command.source <(kubectl completion bash)`；B 两处均正确分行。
- 7 个导航词在 B 的输出中命中 0 个，在现状输出中命中 5 个。
- 非 kubernetes.io 抽样（新抓 5 页）：Sphinx/RTD、Docusaurus、NVIDIA 文档站命中 `<main>`；
  RFC Editor 与 NFD 文档站无 `<main>`/`<article>`，按设计退回全文，输出与现状逐字节相同（无回归）。
- 现有 `verify_sources.check_source()` 对加了 `格式`/`HTTP状态`/`原始sha256`/`去噪` 四个字段的头部返回 `[]`（无错）。
- `npm test` 全绿（10 + 12 个用例），未改动任何受跟踪文件。
- 仓库现状：`docs/research/` 中 `sha256 <12位>` 引用 1052 处、`Lxxx` 行号引用 1791 处，分布在 22 个文件；
  `scratch/topics/*/sources/` 共 126 份、合计 4 355 115 字节；`.gitignore` 第 2 行 `scratch/`，`git ls-files scratch` 为 0。

已验证（官方文档，2026-12-01 打开原文，落盘在 `scratch/spike-research/sources/`）：

- WARC 1.1 规范：四个 shall 字段；两个 digest 字段均为 `optional` 且 "No particular algorithm is recommended."；
  response 含完整响应头是 "should"；revisit 的目的是 "reduce storage redundancy"。
  `https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/`
- LoC Recommended Formats Statement「i. Web Archives」A. Formats 的 **Preferred** 列是 WARC（已解析 raw HTML 确认列头）。
  `https://www.loc.gov/preservation/resources/rfs/webarchives.html`
- LoC FDD fdd000236：External dependencies = "User access depends on large-scale indexing of a corpus."
  `https://www.loc.gov/preservation/digital/formats/fdd/fdd000236.shtml`
- RFC 8493 §1.1：BagIt 是 "a set of hierarchical file layout conventions designed to support storage and transfer
  of arbitrary digital content"；对「是否适合单次抓取」规范保持沉默。`https://www.rfc-editor.org/rfc/rfc8493.txt`
- GNU wget 手册的 WARC 选项（`--warc-file`、`--no-warc-digests` 等）。`https://www.gnu.org/software/wget/manual/wget.html`
- warcio 1.8.2 / Apache-2.0；bagit-python 1.9.0（2025-06-13）/ 零运行期依赖；
  ArchiveBox 0.9.77 / Python>=3.13 / 39 个运行期依赖；trafilatura 2.4.0 / Apache-2.0 / 6 个运行期依赖含 lxml。

未验证 / 未找到：

- 「WARC 1.1 = ISO 28500:2017」：IIPC 1.1 原文中未找到 "28500:2017"，不作为依据。
- WARC 1.1 官方 changelog：未找到；1.0→1.1 的差异清单是对两份官方原文做 diff 得到的，属实测。
- trafilatura 官方文档中的输出确定性/可复现承诺：未找到（12 个核心文档页全文 grep，仅命中一条关于
  去重缓存的反向注意事项）。
- 跨机器、跨上游版本的可复现性：未测。
- bagit-python 的 CC0 为推定（仓库根无 LICENSE 文件，依 classifier 与 README 徽标）。
- wget 默认行为（gzip、digests、CDX）由子代理在本机实测得出，我未复测。
