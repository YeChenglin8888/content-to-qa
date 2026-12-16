# content-to-qa

<p align="center">
  <strong>轻量、高并发、极省 Token 的非结构化 JSONL 批量转问答对（QA Pairs）工具</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-brightgreen.svg" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/Interface-CLI%20%2B%20Tkinter%20GUI-orange.svg" alt="CLI + GUI">
  <img src="https://img.shields.io/badge/License-MIT-lightgrey.svg" alt="MIT License">
</p>

`content-to-qa` 专为将教材、知识库、文档切片等非结构化 JSONL 数据批量转换为高质量、可溯源的问答对（`{"question", "answer", "source"}`）而设计。提供 **桌面图形界面（Tkinter）** 与 **命令行（CLI）** 两种使用方式，纯 Python 标准库实现，**零第三方依赖**，开箱即用。

---

## 核心特性

- **零依赖开箱即用**：完全基于 Python 标准库（`urllib`、`tkinter`、`concurrent.futures` 等）编写，无需 `pip install`。
- **极省 Token 的「原文抽取」模式（默认）**：
  - 本地按标点切句并编号，模型**仅输出「问题 + 句号索引」**（如 `[0, 1]`），不复写长段原文；
  - 程序本地拼回原句作为 `answer`，**100% 忠实原文、零幻觉**，输出 Token 消耗相比传统重写方式大幅降低；
  - 同时保留「模型改写（`rewrite`）」模式，适合需要模型顺手润色或修正 OCR 错别字的场景。
- **批量打包 + 单条自动兜底**：自动将多条文本按条数与字符上限打包成单次请求，平摊 System Prompt 成本；若某批解析异常或漏项，自动降级为单条重试。
- **支持关闭思考链与 Prompt Caching**：可一键禁用推理模型的 `thinking` 输出，并为 Anthropic 系统提示词附加 `cache_control`，进一步压缩吞吐量。
- **并发请求 + 严格按原序写入**：采用滑动窗口按序提交机制，后台多线程并发加速，写入 `qa.jsonl` 时严格保持与输入 `content` 一致的顺序，方便人工逐条排查核验。
- **O(1) 追加式断点续传**：进度通过增量追加 `progress.log` 记录，万级以上大文件可随时暂停或中断续跑，无整文件重写 I/O 瓶颈。
- **双协议兼容**：同时支持 **Anthropic**（`/v1/messages`）与 **OpenAI**（`/v1/chat/completions`）兼容接口，支持本地代理免 Key 或云端 API Key。

---

## 输入与输出格式

### 输入格式（JSONL / TXT，每行一条 JSON）

```json
{"content": "HTTP 是一种无状态的应用层协议，通常运行在 TCP 之上，用于在客户端和服务器之间传输超文本等资源。每个 HTTP 请求相互独立，服务器默认不会保留前一次请求的状态，因此实际应用中常借助 Cookie 或 Token 来维持用户会话。", "dic": "计算机基础#网络协议#HTTP 协议简介"}
```

> `source` 字段会自动从输入行的 `dic`、`dir_sim`、`source` 或 `book` 中按优先级提取并原样透传。

### 输出格式（`<输出目录>/qa.jsonl`）

```json
{"question": "HTTP 是一种什么类型的协议？它通常运行在哪一层协议之上？", "answer": "HTTP 是一种无状态的应用层协议，通常运行在 TCP 之上，用于在客户端和服务器之间传输超文本等资源。", "source": "计算机基础#网络协议#HTTP 协议简介"}
{"question": "由于 HTTP 默认无状态，实际应用中通常如何维持用户会话？", "answer": "每个 HTTP 请求相互独立，服务器默认不会保留前一次请求的状态，因此实际应用中常借助 Cookie 或 Token 来维持用户会话。", "source": "计算机基础#网络协议#HTTP 协议简介"}
```

完整合成示例可查看 [examples/sample_input.jsonl](examples/sample_input.jsonl) 与 [examples/sample_output/qa.jsonl](examples/sample_output/qa.jsonl)。

---

## 快速开始

### 环境要求

- **Python 3.10+**（Windows 安装 Python 时自带 `tkinter`；无需安装任何额外依赖包）

```bash
git clone https://github.com/YeChenglin8888/content-to-qa.git
cd content-to-qa
```

### 方式一：图形界面（推荐）

```bash
python gui.py
```

Windows 用户也可直接双击 `start-gui.bat` 无控制台黑框启动。

界面支持配置：
- 输入 JSONL/TXT 文件与输出目录
- 接口协议（`anthropic` / `openai`）、接口地址、模型名称、API Key（本地免 Key 可留空）
- 生成模式（`原文抽取` / `模型改写`）、每条问答数、打包条数、并发数、仅跑前 N 个 `content`
- 开关选项：`短文本自适应`、`关闭思考链`、`断点续传`
- 实时显示进度条、已生成问答数、请求次数、输入/输出 Token 消耗与预计剩余时间（ETA）

### 方式二：命令行批处理

**1. 先试跑前 10 个 `content` 验证效果：**

```bash
python converter.py \
  --input examples/sample_input.jsonl \
  --output examples/demo_qa \
  --endpoint http://127.0.0.1:8000/v1/messages \
  --api-mode anthropic \
  --model your-model-name \
  --qa-count 3 \
  --limit 10 \
  --reset
```

**2. 使用 OpenAI 兼容接口全量运行：**

```bash
python converter.py \
  --input your_data.jsonl \
  --output your_data_qa \
  --endpoint https://api.openai.com/v1/chat/completions \
  --api-mode openai \
  --model gpt-4o-mini \
  --api-key sk-xxxxxx \
  --qa-count 3 \
  --batch-size 4 \
  --workers 6
```

---

## 参数说明

| CLI 参数 | 界面对应项 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `--input` | 输入 JSONL 文件 | 必填 | 输入 `.jsonl` 或 `.txt` 文件路径（过滤空 `content`） |
| `--output` | 输出目录 | `<文件名>_qa` | 输出文件夹路径 |
| `--api-mode` | 接口协议 | `anthropic` | `anthropic` 或 `openai` |
| `--endpoint` | 接口地址 | `http://127.0.0.1:8000/v1/messages` | 模型 API 地址（以 `/v1` 结尾会自动补全后缀） |
| `--model` | 模型名称 | `your-model-name` | 目标模型 ID |
| `--api-key` | API Key | 空 | 云端接口密钥；本地免鉴权服务留空即可 |
| `--mode` | 生成模式 | `extract` | `extract`（句编号原文抽取）/ `rewrite`（模型改写） |
| `--qa-count` | 每条问答数 | `3` | 每个 `content` 的参考问答数（优先保证质量，信息有限时允许少于 n 条，长段最多 n+2 条） |
| `--no-adaptive` | 短文本自适应 | 开启 | 默认开启：极短文本自动降为 1~2 条防重复凑数 |
| `--batch-size` | 打包条数 | `4` | 单次请求最多打包的 `content` 条数 |
| `--workers` | 并发数 | `6` | 并发工作线程数 |
| `--limit` | 前 N 个 content | `0` | 仅处理前 N 个有效 `content`（`0` 表示全部） |
| `--enable-thinking` | 关闭思考链 | 默认关闭 | 传此参数（或取消界面勾选）以保留模型思考链 |
| `--reset` | 断点续传 | 默认续传 | 传此参数（或取消界面勾选）清空旧输出从头重跑 |

---

## 输出目录与断点续传机制

每次转换会在指定的 `<输出目录>` 下统一生成以下文件：

```text
<输出目录>/
├── qa.jsonl       # 生成的问答对结果（严格按原 content 顺序排列）
├── progress.log   # 追加式进度日志（记录已完成的原行号）
└── failed.jsonl   # 仅在有失败条目时生成，记录行号、source 与报错信息
```

- **开启断点续传（默认）**：再次运行同一输出目录时，自动读取 `progress.log` 跳过已完成条目，仅补跑未完成或上次失败的条目，结果追加到 `qa.jsonl`。
- **关闭断点续传（`--reset`）**：运行前清空 `qa.jsonl`、`progress.log` 与 `failed.jsonl`，适合修改模型或参数后从头重跑。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。