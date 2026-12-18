## Paper WithU v0.2.0（Windows 桌面端首版）

面向 AI/ML 研究者的轻量级顶会论文收集、筛选、归纳与归档桌面客户端，输出干净标准的本地语料目录，便于直接交接给任意 AI Agent 深度处理。

### 核心功能

- **极简三栏桌面体验**：围绕「会议 / 筛选 / 专题」三大核心流程设计，采用浅/深暖色双主题、统一 14–15px 舒适字号（内置离线 Source Serif 4 与 Inter 字体）及低饱和暖大地等级色阶。
- **多顶会统一订阅与索引**：支持 OpenReview API v2、ACL Anthology、PMLR、CVF、ECVA、NeurIPS Proceedings 与 Hugging Face 镜像，自动扫描本地已有归档并写入 SQLite FTS5 全文索引，千篇级检索毫秒响应。
- **方向订阅与按需下载**：按关键词、会议来源、录用等级（Award / Oral / Spotlight / Highlight / Findings / Poster）和星标规则持续归集论文，先筛后下，支持实时 SSE 进度队列与断点续传。
- **AI Agent 标准语料导出**：一键导出自描述语料包（`manifest.json`、`metadata.jsonl`、`papers.bib` 及按规则硬链接分组的 `pdfs/`），支持一键复制路径与上下文交给 Antigravity、Claude Code、Codex 等工具。

### Windows 安装说明

1. 下载下方 `Paper WithU_0.2.0_x64-setup.exe` 安装包并双击安装（当前用户模式，无需管理员权限，内置独立本地引擎，无需预先安装 Python 或 Node.js）。
2. 默认论文库保存在 `Documents\PaperWithU`；如需自定义路径，可在启动前设置环境变量 `PAPER_WITHU_LIBRARY`。
3. 抓取 OpenReview 托管的顶会数据时，可在应用右上角「设置」中填入 `OPENREVIEW_TOKEN`。
