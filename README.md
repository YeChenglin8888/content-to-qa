# content-to-qa

<p align="center">
  <strong>非结构化 JSONL 批量转问答对工具</strong><br>
  <sub>High-Throughput, Token-Efficient JSONL to QA Pair Generator for LLM SFT &amp; RAG</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-brightgreen.svg" alt="Zero Dependencies">
  <img src="https://img.shields.io/badge/Interface-CLI%20%2B%20Tkinter%20GUI-orange.svg" alt="CLI + GUI">
  <img src="https://img.shields.io/badge/Protocol-Anthropic%20%7C%20OpenAI-purple.svg" alt="Anthropic | OpenAI">
  <img src="https://img.shields.io/badge/License-MIT-lightgrey.svg" alt="MIT License">
</p>

<p align="center">
  <a href="#一键下载并部署到桌面windows">一键部署</a> ·
  <a href="#核心特性">核心特性</a> ·
  <a href="#项目目录结构">目录结构</a> ·
  <a href="#输入与输出格式">输入输出</a> ·
  <a href="#参数说明">参数说明</a> ·
  <a href="#输出目录与断点续传机制">断点续传</a>
</p>

`content-to-qa` 专为将教材、知识库、文档切片等非结构化 JSONL 数据批量转换为高质量、可溯源的问答对（`{"question", "answer", "source"}`）而设计。纯 Python 标准库实现，**零第三方依赖**，提供 **Tkinter 桌面图形界面** 与 **命令行（CLI）** 两种方式，适合大模型微调（SFT）与检索增强生成（RAG）评测集构建。

---

## 一键下载并部署到桌面（Windows）

> 前置要求：已安装 **Python 3.10+**（[官网下载](https://www.python.org/downloads/)），无需安装 Git 或任何第三方 pip 包。

### 方式一：PowerShell 一行命令一键安装 + 创建桌面快捷方式（推荐）

打开 Windows PowerShell，直接运行：

```powershell
irm https://raw.githubusercontent.com/YeChenglin8888/content-to-qa/main/scripts/install.ps1 | iex
```

如需自定义安装路径（例如安装到 D 盘 `D:\content-to-qa`）：

```powershell
$env:CONTENT_TO_QA_DIR="D:\content-to-qa"; irm https://raw.githubusercontent.com/YeChenglin8888/content-to-qa/main/scripts/install.ps1 | iex
```

脚本会自动完成：
1. 检测 Python 3.10+ 环境；
2. 拉取仓库（已装 Git 则 `git clone`，未装 Git 自动下载 GitHub ZIP 解压）；
3. 在桌面自动创建 **「JSONL转问答对」** 快捷方式（无命令行黑框，双击即开 GUI）。

### 方式二：手动下载 / Git Clone 后双击生成快捷方式

```bash
git clone https://github.com/YeChenglin8888/content-to-qa.git
cd content-to-qa
```

- 双击 **`scripts\install-desktop-shortcut.bat`**：一键在桌面生成「JSONL转问答对」快捷方式；
- 或直接双击 **`scripts\start-gui.bat`** / 运行 `python gui.py` 启动图形界面。

### 方式三：作为 Python 包安装（可选）

```bash
pip install .
content-to-qa-gui   # 启动图形界面
content-to-qa --help # 查看命令行参数
```

---

## 核心特性

- **零依赖开箱即用**：完全基于 Python 标准库（`urllib`、`tkinter`、`concurrent.futures` 等）编写，无需 `pip install`。
- **极省 Token 的「原文抽取」模式（默认）**：
  - 本地按标点切句并编号，模型**仅输出「问题 + 句号索引」**（如 `[0, 1]`），不复写长段原文；
  - 程序本地拼回原句作为 `answer`，**100% 忠实原文、零幻觉**，输出 Token 消耗相比传统重写方式大幅降低；
  - 同时保留「模型改写（`rewrite`）」模式，适合需要模型顺手润色或修正 OCR 错别字的场景。
- **质量优先的灵活数量控制**：围绕目标数量生成（信息丰富段落略多 `1~2` 条，稀疏片段宁缺毋滥允许少于目标数），自动同段去重。
- **批量打包 + 单条自动兜底**：自动将多条文本按条数与字符上限打包成单次请求，平摊 System Prompt 成本；若某批解析异常或漏项，自动降级为单条重试。
- **支持关闭思考链与 Prompt Caching**：可一键禁用推理模型的 `thinking` 输出，并为 Anthropic 系统提示词附加 `cache_control`，进一步压缩吞吐量。
- **并发请求 + 严格按原序写入**：采用滑动窗口按序提交机制，后台多线程并发加速，写入 `qa.jsonl` 时严格保持与输入 `content` 一致的顺序，方便人工逐条排查核验。
- **O(1) 追加式断点续传**：进度通过增量追加 `progress.log` 记录，万级以上大文件可随时暂停或中断续跑，无整文件重写 I/O 瓶颈。
- **双协议兼容**：同时支持 **Anthropic**（`/v1/messages`）与 **OpenAI**（`/v1/chat/completions`）兼容接口，支持本地代理免 Key 或云端 API Key。

---

## 项目目录结构

```text
content-to-qa/
├── README.md                          # 项目说明文档
├── LICENSE                            # MIT 开源协议
├── pyproject.toml                     # 包配置与命令行入口定义
├── converter.py                       # 根目录命令行快捷入口
├── gui.py                             # 根目录图形界面快捷入口
├── src/
│   └── content_to_qa/                 # 核心源码包
│       ├── __init__.py                # 版本与本地配置路径解析
│       ├── __main__.py                # python -m content_to_qa 入口
│       ├── converter.py               # 并发批处理引擎、句编号抽取与按序提交
│       └── gui.py                     # Tkinter 桌面图形界面
├── scripts/                           # Windows 部署与快捷启动脚本
│   ├── install.ps1                    # 一键下载部署并创建桌面快捷方式
│   ├── install-desktop-shortcut.bat   # 本地双击创建桌面快捷方式
│   └── start-gui.bat                  # 无黑框启动 GUI
└── examples/                          # 合成示例数据
    ├── sample_input.jsonl
    └── sample_output/
        └── qa.jsonl
```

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

## 命令行批处理示例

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

## 适用场景

- **LLM 微调数据合成（SFT Dataset）**：将教材、行业手册、法规条文等结构化/半结构化切片转为高质量中文问答语料。
- **RAG 检索与问答评测集（RAG Eval）**：以极低 Token 成本批量构建带 `source` 溯源路径的标准问答基准集。
- **本地模型与代理适配**：开箱兼容 DeepSeek、Qwen、Claude、OpenAI、Ollama 及各类本地 OpenAI/Anthropic 协议映射。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。