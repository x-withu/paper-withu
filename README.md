<p align="center">
  <img src="./.github/assets/logo.svg" alt="Paper WithU Logo" width="96"/>
</p>

<h1 align="center">Paper WithU</h1>

<p align="center">
  <strong>
    面向 AI/ML 研究者的顶会论文订阅、筛选与归档桌面客户端
  </strong>
</p>

<p align="center">
  <a href="https://github.com/x-withu/paper-withu/releases">
    <img src="https://img.shields.io/github/v/release/x-withu/paper-withu?color=E47C56&label=release" alt="Release"/>
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.12+-3776AB" alt="Python 3.12+"/>
  </a>
  <a href="https://v2.tauri.app/">
    <img src="https://img.shields.io/badge/tauri-v2-24C8DB" alt="Tauri v2"/>
  </a>
  <a href="./LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-6E977B" alt="MIT License"/>
  </a>
</p>

- **多顶会统一订阅**：支持 OpenReview API v2、ACL Anthology、PMLR、CVF、ECVA、NeurIPS Proceedings 与 Hugging Face 镜像。
- **先筛后下**：本地 SQLite FTS5 毫秒级全文检索，按会议、Track、录用等级（Award / Oral / Spotlight 等）与星标筛选后再下载 PDF。
- **方向专题归集**：将常用研究方向保存为专题规则，新同步会议自动命中并补齐缺失 PDF。
- **AI Agent 语料导出**：一键导出自描述目录（`manifest.json`、`metadata.jsonl`、`papers.bib` 与硬链接分组 `pdfs/`），直接交给任意 AI Agent 处理。

## Windows 客户端

前往 [Releases](https://github.com/x-withu/paper-withu/releases) 下载 `Paper WithU_*_x64-setup.exe`，双击安装即可使用（内置独立引擎，默认论文库位于 `Documents\PaperWithU`，抓取 OpenReview 会议可在右上角「设置」中填入 `OPENREVIEW_TOKEN`）。

## 命令行与源码运行

```bash
git clone git@github.com:x-withu/paper-withu.git
cd paper-withu
uv sync

# 启动本地客户端界面（http://127.0.0.1:7420）
uv run paper-withu ui

# 命令行批量下载（OpenReview 会议需先在 .env 中配置凭据并执行 auth-openreview）
uv run paper-dl auth-openreview
uv run paper-dl download "NeurIPS 26" --all-tracks --tier top --group-by-track --group-by-decision
```

## 开源协议

[MIT](./LICENSE)
