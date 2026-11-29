# 0012 构建产物 public/ 入库，Cloudflare 只部署、不再构建，CI 校验一致

- 状态：Superseded in part by 0013
- 日期：2026-11-29
- 决策人：kitsnail

## 背景与问题

Cloudflare Workers Builds 每次构建都要重新准备 Python 环境，耗时长（这是 kitsnail 的观察；构建日志只在 dashboard，未导出核实）。
构建命令只依赖 Python 标准库（`python3 -I tools/build.py`），拖慢的主要是环境准备（kitsnail 的观察，未核实）。
不改，每次推送都要等这段环境准备。

## 备选方案

- A：`public/` 入库，Cloudflare 构建命令清空，只部署仓库里已有的产物；CI 校验入库产物与源码一致。
- B：本地执行 `wrangler deploy` 上传，不经 Cloudflare 构建。
- C：不改位置，只想办法提速构建环境（例如依赖 Cloudflare 构建环境的 Python 缓存）。未验证 Cloudflare 构建环境是否有此类缓存，此为推测。

## 决定

选 **方案 A**，因为它保留「合并即上线」的链路（Git 集成照旧），且不引入本机上传凭据；代价是 PR 里多出产物 diff，由 CI 的一致性检查兜底。
方案 B 把发布挪到本机，丢掉合并即发布；方案 C 依赖未核实的推测。

具体做法：

- `.gitignore` 不再忽略 `public/`；`public/` 随提交入库。
- `.github/workflows/build.yml` 在「构建」步骤之前新增「入库产物与源码一致」：用 `tools/build.py --out` 重新构建到临时目录，再 `diff -r` 与入库的 `public/` 比较，不一致则失败并提示重新构建并提交。
- Cloudflare dashboard 的构建命令留空，部署命令仍为 `npx wrangler deploy`，assets 目录仍是 `./public`。

## 后果

- 好处：Cloudflare 每次只做部署，不再准备 Python 环境；部署内容可在仓库里逐字节核对。
- 代价：
  - PR 里出现产物 diff（`public/` 下的 HTML 与 `sitemap.xml` 等），审查时看 `src/` 与 `tools/` 即可。
  - 忘了重新构建，CI 的「入库产物与源码一致」会拦下。
  - 切换顺序有硬约束（见下），顺序反了，构建会当场失败。
- **切换顺序要点**：必须先让含 `public/` 的提交进 `main`，再清空 dashboard 的构建命令；反过来，构建命令已清空而 `public/` 不在仓库里，部署会当场失败（`assets.directory` 指向的目录不存在）。
  本次 kitsnail 已先在 dashboard 清空构建命令，因此本 PR 分支必须自带 `public/`，否则非生产分支的预览构建会失败。
- 何时重新评估：产物 diff 的噪声明显影响审查时；或 Cloudflare 构建环境准备时间缩短到可以接受时（届时可重新评估是否保留入库）。

## 证据

本 ADR 写作时的验证范围（均在分支 `feat/commit-public-artifacts` 上本地执行）：

- 已验证：CI 步骤的两条命令（`python3 -I tools/build.py --out <临时目录>` 与 `diff -r public <临时目录>`）在源码未改时退出码为 0；在 `src/404.body.html` 末尾加一个空格、未重新构建时，`diff -r` 退出码为 1，并输出差异（`public/404.html` 与重建结果不同）。还原后退出码回到 0。
- 已验证：`npm test`、`npm run build`、`npm run check:deploy` 退出码均为 0；`check:deploy` 输出 `Read 9 files from the assets directory .../public`、`--dry-run: exiting now.`；`python3 -I tools/build.py --out <临时目录>` 与 `public/` 做 `diff -r` 无差异。
- 已验证：`git ls-files public` 列出 9 个文件（`sitemap.xml`、`_headers`、`404.html`、`index.html` 等）。
- 未验证：Cloudflare dashboard 的实际构建命令设置（只能由 kitsnail 确认）；Cloudflare 构建环境准备耗时的具体数值（kitsnail 观察，日志未导出）；合并后 `main` 的生产部署是否成功。
- 未改动 ADR 0001、0002：二者未规定「产物不入库」或「由 Cloudflare 构建」，无需部分取代。
