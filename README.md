# Mini-OpenClaw

<p align="center">
  基于 LangChain 的本地 AI Agent 开发平台<br>
  文件优先 · 可解释 · 可扩展
</p>


---

## 这是什么

Mini-OpenClaw 是一个**本地运行的 AI Agent 工作台**，参考 [OpenClaw](https://github.com/openclaw/openclaw) 的设计理念构建。

你和它聊天，它调用大模型回答问题，还能自动执行工具（搜索知识库、读写文件、运行代码、抓取网页）。所有数据存在你本地磁盘上，没有数据库依赖。

**它和别的 Agent 项目不一样的地方：**

| 传统 Agent | Mini-OpenClaw |
|-----------|---------------|
| 记忆藏在向量库里，看不到 | 记忆是 Markdown 文件，直接打开编辑 |
| 技能写死在代码里 | 技能 = SKILL.md，Markdown 即插件 |
| Prompt 埋在代码深处 | Prompt 由 6 个 Markdown 文件实时拼装 |
| 工具调用不透明 | 前端可见 token 流、工具调用链、检索过程 |
| 依赖 MySQL / Redis | 纯文件系统，零基础设施 |

---

## 功能一览

### 流式对话

基于 FastAPI SSE 协议，token 级实时响应。Agent 自主决定是否调用工具、调哪个、调几次。

### 三层记忆系统

```text
对话中写入经验 ──→ memory/2026-04-08.md（日记文件）
                        │
                        │ 日记积累超阈值
                        ▼
                  LLM 蒸馏合并 ──→ memory/MEMORY.md（综合记忆）
                                       │
                                       │ 每次对话全量加载
                                       ▼
                                  系统提示词
```

- **会话记忆**：长对话自动压缩为摘要，原文归档
- **长期记忆**：Agent 通过 `save_memory` 工具写入日记，日记积累后由 LLM 自动蒸馏
- **向量索引**：基于 LlamaIndex 构建，支持 RAG 模式按语义检索注入
- **自动更新**：Agent 可自动更新用户画像（USER.md）、行为规范（AGENTS.md）

### Skills 即插件系统

技能不是 Python 函数，而是 Markdown 文件：

```text
skills/get_weather/SKILL.md          ← 天气查询
skills/web-search/SKILL.md           ← 联网搜索（Tavily）
skills/rag-skill/SKILL.md            ← 知识库检索（PDF/Excel/MD）
skills/retry-lesson-capture/SKILL.md ← 失败经验沉淀
```

新增技能只需创建目录 + `SKILL.md`，重启自动生效。

### 可解释的 Prompt

系统提示词每次请求实时拼装，来源是 6 个独立 Markdown 文件：

```text
SKILLS_SNAPSHOT.md  ──  技能清单（自动生成）
workspace/SOUL.md   ──  Agent 灵魂与价值观
workspace/IDENTITY.md ── Agent 身份信息
workspace/USER.md   ──  用户画像
workspace/AGENTS.md ──  行为规范
memory/MEMORY.md    ──  长期记忆
```

改完文件，下一轮对话立即生效。

### 7 个 Agent 工具

| 工具 | 功能 |
|------|------|
| `terminal` | 执行 shell 命令（拦截危险命令） |
| `python_repl` | 执行 Python 代码（子进程隔离） |
| `fetch_url` | 抓取网页，HTML 自动转 Markdown |
| `read_file` | 读取本地文件（防路径穿越） |
| `search_knowledge_base` | 混合检索知识库（语义 + 关键词） |
| `save_memory` | 保存经验到日记文件 |
| `update_profile` | 更新用户画像 / 行为规范 |

---

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+

### 1. 启动后端

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate       # Windows
# source .venv/bin/activate   # Mac/Linux
pip install -r requirements.txt
copy .env.example .env       # 编辑 .env 填入 API Key
uvicorn app:app --host 0.0.0.0 --port 8002 --reload
```

`.env` 至少填写：

```env
LLM_API_KEY=your_key           # LLM 密钥（智谱/DeepSeek/通义/OpenAI）
EMBEDDING_API_KEY=your_key      # Embedding 密钥（知识库搜索需要）
TAVILY_API_KEY=your_key         # 联网搜索技能（可选但推荐）
```

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev
```

打开 [http://localhost:3000](http://localhost:3000)。

### 3. 试试看

- 发一条消息，观察流式输出和工具调用链
- 打开右侧 Inspector，查看和编辑 `memory/MEMORY.md`
- 新建一个 skill 目录，观察 Agent 如何即时感知
- 开启 RAG 模式，问一个和长期记忆相关的问题

---

## 项目结构

```text
mini-openclaw/
├── backend/
│   ├── api/                 # 路由层：聊天、会话、文件、压缩、配置
│   ├── graph/               # Agent 核心：编排、提示词、会话、记忆、蒸馏
│   ├── tools/               # 7 个 LangChain 工具
│   ├── workspace/           # 人格配置：SOUL / IDENTITY / USER / AGENTS
│   ├── skills/              # 技能插件目录
│   ├── memory/              # 长期记忆（MEMORY.md + 日记文件）
│   ├── knowledge/           # 本地知识库（PDF / Excel / MD / JSON）
│   ├── sessions/            # 会话数据（JSON 文件）
│   ├── storage/             # 向量索引缓存
│   ├── app.py               # FastAPI 入口
│   └── config.py            # 多提供商 LLM / Embedding 配置
└── frontend/
    └── src/
        ├── components/      # 三栏 UI、聊天面板、文件编辑器（Monaco）
        └── lib/             # API 客户端与状态管理
```

---

## 支持的模型

| 提供商 | 默认模型 | 别名 |
|--------|----------|------|
| 智谱 (zhipu) | glm-5 | glm |
| 百炼 (bailian) | qwen3.5-plus | qwen, dashscope |
| DeepSeek | deepseek-chat | - |
| OpenAI | gpt-4.1-mini | - |

在 `.env` 中通过 `LLM_PROVIDER` 切换，运行时无需重启（通过配置 API）。

---

## 详细文档

| 文档 | 内容 |
|------|------|
| [BACKEND_ARCHITECTURE.md](BACKEND_ARCHITECTURE.md) | 后端架构详解：各模块职责、数据流、API 一览 |
| [MEMORY_SYSTEM.md](MEMORY_SYSTEM.md) | 记忆系统详解：三层架构、日记写入、蒸馏机制、RAG 索引 |
| [SKILLS_SYSTEM.md](SKILLS_SYSTEM.md) | 技能系统详解：扫描注册、各技能说明、如何创建新技能 |

---

## 技术栈

- **后端：** Python, LangChain, FastAPI, LlamaIndex, tiktoken, httpx, html2text, PyYAML, Pydantic
- **前端：** Next.js 14, React 18, TypeScript, Tailwind CSS, Monaco Editor

---

