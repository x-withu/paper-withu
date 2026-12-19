<p align="center">
  <img src="./.github/assets/logo.svg" alt="Paper WithU Logo" width="80"/>
</p>

<h1 align="center">Paper WithU</h1>

<p align="center">
  <strong>计算机领域会议与期刊论文批量下载 CLI</strong>
</p>

<p align="center">
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.12+-3776AB" alt="Python 3.12+"/>
  </a>
  <a href="https://docs.astral.sh/uv/">
    <img src="https://img.shields.io/badge/uv-managed-DE5FE9" alt="uv"/>
  </a>
</p>

## 定位

`paper-withu`（命令：`paper-dl` / `paper-withu`）专注于按会议或期刊批量下载计算机领域论文 PDF 与结构化元数据（`metadata.jsonl`、`manifest.json`）。完整参数与示例直接运行 `paper-dl --help` 查看。

## 安装（交给 Agent）

将本仓库链接直接发给你的 AI Agent：

```text
https://github.com/x-withu/paper-withu
```

> **Agent 安装指引**：执行以下安装命令并检查状态，随后提醒用户提供所需的鉴权方式和具体下载指令：
>
> 1. 安装 CLI：`uv tool install git+https://github.com/x-withu/paper-withu.git`（源码调试用 `uv sync` + `uv run paper-dl`）。
> 2. 运行 `paper-dl --help` 和 `paper-dl list-sources` 确认安装成功与当前鉴权状态。
> 3. 向用户确认：
>    - 目标会议/期刊与年份、Track 或等级过滤条件、输出目录、是否需要 `--fallback-arxiv` 或 `--metadata-only`；
>    - 若目标涉及 OpenReview（如 NeurIPS、ICLR、COLM、TMLR PDF）或希望提高 HF / Crossref 限额，提醒用户提供对应鉴权方式（`OPENREVIEW_TOKEN` 或 `OPENREVIEW_USERNAME`+`OPENREVIEW_PASSWORD`，可选 `HF_TOKEN`、`CROSSREF_MAILTO`）。

## 鉴权说明

环境变量按优先级从进程环境、`./.env`、`~/.config/paper-withu/.env` 读取：

- **免鉴权直下**：ACL Anthology、PMLR、CVF、ECVA、NeurIPS Proceedings、JMLR、IJCAI、USENIX（OSDI/NSDI/FAST/ATC/Security）、PVLDB、RSS、PoPETs、NDSS。
- **OpenReview 鉴权**：用于 OpenReview 托管的会议及 TMLR PDF。设置 `OPENREVIEW_TOKEN`，或设置 `OPENREVIEW_USERNAME` + `OPENREVIEW_PASSWORD` 后运行 `paper-dl auth-openreview` 缓存 7 天 token。
- **可选配置**：`HF_TOKEN`（Hugging Face 镜像限额提升）、`CROSSREF_MAILTO`（Crossref polite pool）。

## 常用命令

```bash
paper-dl --help
paper-dl list-sources
paper-dl list-tracks "NeurIPS 26"
paper-dl inspect "JMLR 2025"
paper-dl download "ACL 2026" --output papers
paper-dl download "OSDI 25" --output papers
paper-dl download "NeurIPS 26" --all-tracks --tier top --group-by-track --group-by-decision
paper-dl download "TPAMI 2025" --fallback-arxiv --metadata-only
```

## 开源协议

[MIT](./LICENSE)
