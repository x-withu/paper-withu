<p align="center">
  <img src="./.github/assets/logo.svg" alt="Paper WithU Logo" width="96"/>
</p>

<h1 align="center">Paper WithU</h1>

<p align="center">
  <strong>
    一款简约的论文管理器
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
</p>

## 软件特性

- **统一的多会订阅**：覆盖 OpenReview、ACL、PMLR、CVF 等顶会与 HF 镜像，多源数据一站聚合，订阅更省心。
- **高效的先筛后下**：本地 SQLite FTS5 毫秒级全文检索，按会议、Track、录用等级与星标筛选，下载更精准。
- **智能的专题归集**：常用研究方向保存为专题规则，新同步会议自动命中并补齐缺失 PDF，归档更轻松。
- **便捷的语料导出**：一键导出自描述目录与硬链接分组，直接交给任意 AI Agent，处理更高效。

## 快速开始

前往 [Releases](https://github.com/x-withu/paper-withu/releases) 下载 `Paper WithU_*_x64-setup.exe`，双击安装即可使用（内置独立引擎，默认论文库位于 `Documents\PaperWithU`，抓取 OpenReview 会议可在右上角「设置」中填入 `OPENREVIEW_TOKEN`）。

## 参与贡献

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
