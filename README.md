<p align="center">
  <img src="./.github/assets/logo.svg" alt="Paper WithU Logo" width="80"/>
</p>

<h1 align="center">Paper WithU</h1>

<p align="center">
  <strong>计算机领域会议与期刊论文批量下载工具</strong>
</p>

<p align="center">
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.12+-3776AB" alt="Python 3.12+"/>
  </a>
  <a href="https://docs.astral.sh/uv/">
    <img src="https://img.shields.io/badge/uv-managed-DE5FE9" alt="uv"/>
  </a>
</p>

## 安装

复制给你的 Agent：

> 执行以下安装命令并检查状态，随后提醒用户提供所需的鉴权方式和具体下载指令：
>
> 1. 安装 CLI：`uv tool install git+https://github.com/x-withu/paper-withu.git`（源码调试用 `uv sync` + `uv run pw`）。
> 2. 运行 `pw --help` 和 `pw list-sources` 确认安装成功与当前鉴权状态。
> 3. 向用户确认：
>    - 目标会议/期刊与年份、Track 或等级过滤条件、输出目录、是否需要 `--fallback-arxiv` 或 `--metadata-only`。
>    - 若目标涉及 OpenReview（如 NeurIPS、ICLR、COLM、TMLR PDF）或希望提高 HF / Crossref 限额，提醒用户提供对应鉴权方式。

## 鉴权说明

环境变量按优先级从进程环境、`./.env`、`~/.config/paper-withu/.env` 读取：

- **免鉴权直下**：ACL Anthology、PMLR、CVF、ECVA、NeurIPS Proceedings、JMLR、IJCAI、USENIX（OSDI/NSDI/FAST/ATC/Security）、PVLDB、RSS、PoPETs、NDSS。
- **OpenReview 鉴权**：用于 OpenReview 托管的会议及 TMLR PDF。设置 `OPENREVIEW_TOKEN`，或设置 `OPENREVIEW_USERNAME` + `OPENREVIEW_PASSWORD` 后运行 `pw auth-openreview` 缓存 7 天 token。
- **可选配置**：`HF_TOKEN`（Hugging Face 镜像限额提升）、`CROSSREF_MAILTO`（Crossref polite pool）。

## 常用命令

```bash
pw --help
pw list-sources
pw list-tracks "NeurIPS 26"
pw inspect "JMLR 2025"
pw download "ACL 2026" --output papers
pw download "OSDI 25" --output papers
pw download "NeurIPS 26" --all-tracks --tier top --group-by-track --group-by-decision
pw download "TPAMI 2025" --fallback-arxiv --metadata-only
```

## 开源协议

[MIT](./LICENSE)
