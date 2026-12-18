<p align="center">
  <img src="./.github/assets/logo.svg" alt="Paper WithU Logo" width="96"/>
</p>

<h1 align="center">Paper WithU</h1>

<p align="center">
  <strong>
    面向顶会论文订阅、追踪、筛选归纳与本地归档的轻量桌面客户端与 CLI，为你的 AI Agent 提供干净完整的论文语料
  </strong>
</p>

<p align="center">
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.12+-3776AB" alt="Python 3.12+"/>
  </a>
  <a href="https://docs.astral.sh/uv/">
    <img src="https://img.shields.io/badge/uv-managed-DE5FE9" alt="uv"/>
  </a>
  <a href="./LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License"/>
  </a>
</p>

## 软件特性

- **多平台自动路由**：统一支持 OpenReview API v2、ACL Anthology、PMLR、CVF、ECVA、NeurIPS Proceedings 与 Hugging Face 归档镜像。
- **Beszel 风格桌面客户端**：采用 Tauri v2 + React / Tailwind 轻量架构与本地 SQLite FTS5 索引，支持毫秒级全文筛选、按 Track 与等级过滤、方向订阅专题归集与实时 SSE 下载队列。
- **面向 AI Agent 的标准语料导出**：一键将筛选后的论文集导出为自描述目录（`manifest.json`、`metadata.jsonl`、`papers.bib` 与按会议/等级硬链接整理的 `pdfs/`），可直接交接给任意 AI Agent 深度处理。
- **一次认证长期复用**：内置 `auth-openreview` 命令完成 MFA 交互登录，自动缓存 7 天有效期的 `OPENREVIEW_TOKEN`。
- **稳健的并发与断点续传**：内置 `tqdm` 进度条、`.part` 原子写入、`%PDF-` 头部校验与 429/5xx 自动重试，中断后直接续跑。

## 桌面客户端

启动本地索引引擎与 Beszel 风格筛选归档界面（自动扫描 `./papers/` 已有归档）：

```bash
# 首次构建前端资源
cd desktop && pnpm install && pnpm build && cd ..

# 启动本地客户端界面（默认 http://127.0.0.1:7420）
uv run paper-withu ui

# 如已安装 Rust 工具链，直接以 Tauri v2 原生桌面窗口运行或打包
cd desktop && pnpm tauri:dev
cd desktop && pnpm tauri:build
```

## 命令行快速开始

安装依赖：

```bash
git clone git@github.com:x-withu/paper-withu.git
cd paper-withu
uv sync
```

配置 OpenReview 凭据（下载托管在 OpenReview 的会议时必填）：

```bash
cp .env.example .env
# 在 .env 中填写 OPENREVIEW_USERNAME 与 OPENREVIEW_PASSWORD

# 完成一次登录（含 TOTP 验证）并将 7 天 Token 写入 .env
uv run paper-dl auth-openreview
```

常用命令：

```bash
# 查看数据源路由与认证状态
uv run paper-dl list-sources

# 查看会议全部 Track 与篇数
uv run paper-dl list-tracks "NeurIPS 26"

# 预览指定 Track 与等级的论文数量
uv run paper-dl inspect "NeurIPS 26" --track Evaluations_and_Datasets_Track --tier oral,spotlight

# 下载指定会议 + 指定 Track + 指定等级论文（按 Track 与等级分目录）
uv run paper-dl download "NeurIPS 26" \
  --track Evaluations_and_Datasets_Track \
  --tier oral,spotlight \
  --group-by-track \
  --group-by-decision

# 一键下载全部 Track 中的优秀论文（top = oral,spotlight,highlight,award）
uv run paper-dl download "NeurIPS 26" --all-tracks --tier top --group-by-track --group-by-decision
uv run paper-dl download "ICML 26" --all-tracks --tier top --group-by-track --group-by-decision
uv run paper-dl download "EMNLP 2026" --all-tracks --tier award --group-by-track

# 全量下载主会论文到本地 ./papers/<venue>_<year>/
uv run paper-dl download "CVPR 2026"
```

环境变量选项：

| 环境变量 | 数据类型 | 默认值 | 变量说明 |
| --- | --- | --- | --- |
| `OPENREVIEW_USERNAME` | `str` | 无 | OpenReview 账号邮箱，用于 `auth-openreview` 登录 |
| `OPENREVIEW_PASSWORD` | `str` | 无 | OpenReview 登录密码 |
| `OPENREVIEW_TOKEN` | `str` | 无 | Bearer Token，运行 `auth-openreview` 后自动写入并复用 |
| `HF_TOKEN` | `str` | 无 | 可选，用于提高 Hugging Face 归档镜像请求限额 |

核心参数选项：

| 参数 | 说明 |
| --- | --- |
| `--track` | 指定 Track（逗号分隔或重复传入，支持精确名或简称如 `datasets`、`position`、`main`） |
| `--tier` | 指定等级或奖项：`top`、`oral`、`spotlight`、`highlight`、`award`、`poster`、`findings` 或自定义关键词 |
| `--all-tracks` | 覆盖该会议下全部可用 Track |
| `--group-by-track` / `--group-by-decision` | 按 Track / 决策等级分目录保存 PDF |
| `--metadata-only` | 仅导出 `metadata.jsonl` 与 `manifest.json` |
| `--fallback-arxiv` | 无官方直链时通过 OpenAlex 与 arXiv 精确标题匹配预印本 |
| `--output` / `--concurrency` / `--limit` / `--no-resume` | 自定义输出路径、并发度、下载数量上限与是否跳过已有 PDF |

## 开源协议

[MIT](./LICENSE)
