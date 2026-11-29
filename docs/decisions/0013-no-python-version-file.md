# 0013 仓库不放 .python-version：Cloudflare 构建镜像会读它并安装 Python

- 状态：Accepted
- 日期：2026-11-29
- 决策人：kitsnail

## 背景与问题

ADR-0012 写「Cloudflare 每次只做部署，不再准备 Python 环境」。合并后 kitsnail 贴出的构建日志显示并非如此：构建命令已清空，
日志仍有 `Detected the following tools from environment: npm@11.19.1, python@3.13.18, nodejs@24.22.1`，随后 `Installing python 3.13.18`。
ADR-0012 的这句话是未经验证的推测，错了。

## 根因

仓库根的 `.python-version`（内容 `3.13`）。官方文档（Workers Builds「Build image」页，2026-11-29 读取）把 `PYTHON_VERSION`、
`.python-version`、`runtime.txt` 列为 Python 版本的指定方式，并说「Builds will use the default versions listed below unless a custom version is detected or specified」。
检测到文件就安装对应版本，与构建命令是否为空无关。该页没有记载跳过 Python 安装或工具检测的办法；`SKIP_DEPENDENCY_INSTALL` 只管依赖安装。

## 备选方案

- A：删除 `.python-version`，CI 的 `setup-python` 改为直接写 `python-version: '3.13'`。**选此方案。**
- B：保留文件，设 `SKIP_DEPENDENCY_INSTALL=1`。官方只说它跳过依赖安装，不涉及 Python 安装，解决不了。

## 决定

选 **A**。`.python-version` 只服务 CI，而 CI 不需要文件。Python 版本只写在 `.github/workflows/build.yml`；
仓库里不放 `.python-version`、`runtime.txt`，dashboard 也不设 `PYTHON_VERSION`。

## 后果

- 好处：Cloudflare 检测不到 Python 版本声明，预期不再安装 Python。
- 代价：换 Python 版本要改 workflow，不再是改一个文件。
- 本机与 CI 的 Python 版本不再由文件同步；构建只依赖标准库，产物由 CI 的「入库产物与源码一致」检查兜底。
- 何时重新评估：合并后的构建日志仍出现 `Installing python` 时（说明还有别的触发源，需要重新查）。

## 证据

- 已验证：kitsnail 贴出的构建日志片段（见背景）；仓库根有 `.python-version`（`3.13`）；官方文档对上述环境变量与文件的描述。
- 未验证：删除文件后 Cloudflare 构建是否不再安装 Python，要看合并后的构建日志，日志只在 dashboard。
- 未验证：Cloudflare 即使无版本声明，是否仍有别的 Python 初始化步骤。
