# Mini-OpenClaw 后端项目架构详解

> 从零搞懂这个项目是怎么跑起来的

---

## 一、项目是什么

Mini-OpenClaw 是一个**本地运行的 AI Agent 工作台**：你用浏览器跟它聊天，它调用大模型（如智谱 GLM、DeepSeek）回答问题，还能自动执行工具（搜索知识库、读写文件、运行代码、抓取网页等），所有数据都存在你本地磁盘上。

---

## 二、整体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                        用户浏览器                            │
│                   (Next.js 前端, 端口 3000)                  │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP / SSE (端口 8002)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                     FastAPI 后端 (app.py)                    │
│  ┌──────────────────────────────────────────────────────┐   │
│  │                    API 路由层 (api/)                  │   │
│  │  chat.py  sessions.py  files.py  tokens.py           │   │
│  │  compress.py  config_api.py                           │   │
│  └──────────────────────┬───────────────────────────────┘   │
│                         │                                   │
│  ┌──────────────────────▼───────────────────────────────┐   │
│  │               核心 Agent 层 (graph/)                  │   │
│  │                                                      │   │
│  │  AgentManager ──→ PromptBuilder ──→ SessionManager   │   │
│  │       │                                      │       │   │
│  │       ▼                                      ▼       │   │
│  │  MemoryIndexer                          sessions/*.json│   │
│  │  MemoryDistiller                        (磁盘文件)    │   │
│  └──────────────────────┬───────────────────────────────┘   │
│                         │                                   │
│  ┌──────────────────────▼───────────────────────────────┐   │
│  │                 工具层 (tools/)                        │   │
│  │  TerminalTool  PythonReplTool  FetchURLTool           │   │
│  │  ReadFileTool  SearchKnowledgeBaseTool                │   │
│  │  SaveMemoryTool  UpdateProfileTool                    │   │
│  │  SkillsScanner                                        │   │
│  └──────────────────────────────────────────────────────┘   │
│                         │                                   │
│  ┌──────────────────────▼───────────────────────────────┐   │
│  │              本地文件系统 (磁盘)                       │   │
│  │  workspace/  memory/  skills/  knowledge/  sessions/  │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

---

## 三、后端目录结构

```
backend/
├── app.py                 # 入口文件：启动 FastAPI 服务器
├── config.py              # 配置管理：读取 .env，管理 LLM/Embedding 设置
├── .env                   # API 密钥（不提交到 Git）
├── .env.example           # .env 模板
│
├── api/                   # API 路由层 —— 接收前端请求
│   ├── chat.py            #   核心聊天接口（流式/非流式）
│   ├── sessions.py        #   会话增删改查
│   ├── files.py           #   文件读写（工作区/记忆/技能/知识库）
│   ├── tokens.py          #   Token 计数（用 tiktoken）
│   ├── compress.py        #   压缩/摘要长对话历史
│   └── config_api.py      #   运行时配置（如 RAG 开关）
│
├── graph/                 # 核心 Agent 层
│   ├── agent.py           #   Agent 管理器：构建 Agent、流式输出、RAG 检索
│   ├── prompt_builder.py  #   系统提示词组装器：把多个 Markdown 文件拼成提示词
│   ├── session_manager.py #   会话持久化：JSON 文件读写、历史压缩
│   ├── memory_indexer.py  #   记忆向量索引：用 LlamaIndex 索引 MEMORY.md
│   └── memory_distiller.py#   记忆蒸馏器：日记文件合并精炼到 MEMORY.md
│
├── tools/                 # 工具层 —— Agent 可以调用的能力
│   ├── __init__.py        #   工具注册表
│   ├── terminal_tool.py   #   终端工具：执行 shell 命令
│   ├── python_repl_tool.py#   Python 执行器
│   ├── fetch_url_tool.py  #   网页抓取
│   ├── read_file_tool.py  #   文件读取
│   ├── search_knowledge_tool.py # 知识库搜索
│   ├── save_memory_tool.py #  保存记忆到日记文件
│   ├── update_profile_tool.py # 更新用户画像/行为规范
│   └── skills_scanner.py  #   技能扫描器
│
├── skills/                # 技能插件目录（详见 SKILLS_SYSTEM.md）
├── knowledge/             # 知识库目录
├── workspace/             # Agent 人格配置文件
├── memory/                # 长期记忆（详见 MEMORY_SYSTEM.md）
├── storage/               # 持久化存储（向量索引文件）
└── sessions/              # 会话数据（JSON 文件）
```
 
---

## 四、核心概念详解

### 4.1 配置系统 (`config.py`)

读取 `.env` 文件，告诉系统用哪个大模型、哪个 embedding 模型。

**支持的 LLM 提供商**：

| 提供商 | 别名 | 默认模型 | base_url |
|--------|------|----------|----------|
| zhipu (智谱) | glm | glm-5 | open.bigmodel.cn |
| bailian (百炼) | qwen, dashscope | qwen3.5-plus | dashscope.aliyuncs.com |
| deepseek | - | deepseek-chat | api.deepseek.com |
| openai | - | gpt-4.1-mini | api.openai.com |

**支持的 Embedding 提供商**：

| 提供商 | 默认模型 | 用途 |
|--------|----------|------|
| bailian | text-embedding-v4 | 知识库/记忆向量索引 |
| openai | text-embedding-3-small | 同上 |

### 4.2 系统提示词组装 (`prompt_builder.py`)

提示词从多个 Markdown 文件**动态拼装**，每个组件有字符数上限（默认 20,000）。

| 组件 | 文件 | 说明 |
|------|------|------|
| Skills Snapshot | `SKILLS_SNAPSHOT.md` | 自动生成的技能清单 |
| Soul | `workspace/SOUL.md` | Agent 灵魂/价值观 |
| Identity | `workspace/IDENTITY.md` | Agent 身份信息 |
| User Profile | `workspace/USER.md` | 用户画像 |
| Agents Guide | `workspace/AGENTS.md` | Agent 行为规范 |
| Long-term Memory | `memory/MEMORY.md` | 长期记忆（RAG 模式下改为检索注入） |

### 4.3 Agent 核心 (`agent.py`)

**AgentManager 是整个后端最核心的类**，职责：

1. 构建系统提示词（`build_system_prompt`）
2. 创建 LangChain Agent（`create_agent` = model + tools + system_prompt）
3. 流式输出（`agent.astream`），产生 SSE 事件：`token`、`tool_start`、`tool_end`、`done`
4. RAG 模式下检索记忆并注入对话历史
5. 生成会话标题（LLM 根据第一条消息生成，≤10 字）
6. 压缩对话历史（LLM 摘要，≤500 字）

### 4.4 会话管理 (`session_manager.py`)

所有对话数据存在本地 JSON 文件中，不用数据库。

```
sessions/
├── a1b2c3d4e5f6.json    ← 一个会话
└── archive/             ← 压缩后的旧消息存档
    └── a1b2c3d4e5f6_1712000100.json
```

单个会话 JSON 结构：

```json
{
  "id": "a1b2c3d4e5f6",
  "title": "关于AI的问题",
  "created_at": 1712000000,
  "updated_at": 1712000100,
  "compressed_context": "之前对话的摘要...",
  "messages": [
    {"role": "user", "content": "什么是RAG？"},
    {"role": "assistant", "content": "RAG是检索增强生成...", "tool_calls": []}
  ]
}
```

**历史压缩**：对话太长时（≥4 条消息），LLM 把前半段压缩成摘要，原文移到 `archive/`。

### 4.5 工具系统 (`tools/`)

Agent 拥有 7 个工具，可以在对话中自主决定何时调用：

| 工具 | 类名 | 功能 | 安全措施 |
|------|------|------|----------|
| `terminal` | TerminalTool | 执行 shell 命令 | 拦截危险命令；30 秒超时 |
| `python_repl` | PythonReplTool | 执行 Python 代码 | 子进程隔离；15 秒超时 |
| `fetch_url` | FetchURLTool | 抓取网页内容 | HTML 自动转 Markdown；15 秒超时 |
| `read_file` | ReadFileTool | 读取本地文件 | 防路径穿越；10,000 字符截断 |
| `search_knowledge_base` | SearchKnowledgeBaseTool | 搜索知识库 | 语义搜索 + 关键词搜索混合 |
| `save_memory` | SaveMemoryTool | 保存经验到日记文件 | 写入 `memory/YYYY-MM-DD.md` |
| `update_profile` | UpdateProfileTool | 更新 USER.md/AGENTS.md | 按章节替换，支持追加 |

---

## 五、启动流程

```
服务器启动 (app.py lifespan)
    │
    ├→ get_settings()              ← 读取配置（.env 文件）
    ├→ refresh_snapshot()          ← 扫描 skills/ 目录，生成 SKILLS_SNAPSHOT.md
    ├→ agent_manager.initialize()  ← 创建 SessionManager，加载工具
    ├→ memory_indexer.configure()  ← 配置记忆索引路径
    │  memory_indexer.rebuild_index() ← 构建 MEMORY.md 向量索引
    └→ init_distiller()            ← 初始化记忆蒸馏器
    │
    └→ 服务器就绪，监听 0.0.0.0:8002
```

---

## 六、一次完整对话的数据流

```
1. 用户在浏览器输入："帮我查一下电商数据里有多少客户"
   │
   ▼
2. 前端 POST /api/chat  {message: "...", session_id: "abc", stream: true}
   │
   ▼
3. api/chat.py 的 chat() 函数接收到请求
   │
   ├→ 加载会话历史（session_manager.load_session_for_agent）
   ├→ 如果是第一条消息，让 LLM 生成会话标题
   │
   ▼
4. 调用 agent_manager.astream(message, history)
   │
   ├→ 检查 RAG 模式是否开启
   │   如果开启 → memory_indexer.retrieve(message) → 得到相关记忆片段
   │
   ├→ 调用 build_system_prompt() 组装系统提示词
   │   读取 SKILLS_SNAPSHOT + SOUL + IDENTITY + USER + AGENTS + MEMORY
   │
   ├→ 调用 _build_agent() 创建 LangChain Agent
   │   Agent = ChatModel + Tools + SystemPrompt
   │
   ├→ 调用 agent.astream() 开始流式输出
   │
   │   Agent 内部决策过程：
   │   ┌─────────────────────────────────┐
   │   │ "我需要先搜索知识库"             │
   │   │ → 调用 search_knowledge_base    │
   │   │   → 返回 customers.xlsx 的信息  │
   │   │                                 │
   │   │ "我需要用 Python 读取 Excel"    │
   │   │ → 调用 python_repl             │
   │   │   → 执行 pandas 代码            │
   │   │   → 返回 "共 1000 条客户记录"   │
   │   │                                 │
   │   │ "现在我可以回答了"              │
   │   │ → 生成最终回答                  │
   │   └─────────────────────────────────┘
   │
   ▼
5. SSE 事件流返回给前端
   event: token       → "根据"
   event: token       → "电商"
   event: tool_start  → {"tool": "search_knowledge_base", ...}
   event: tool_end    → {"output": "customers.xlsx: ..."}
   event: token       → "知识库中有..."
   event: done        → {"content": "完整回答"}
   │
   ▼
6. 保存消息到会话文件
   session_manager.save_message(session_id, "user", "帮我查...")
   session_manager.save_message(session_id, "assistant", "根据数据...", tool_calls=[...])
   │
   ▼
7. 前端展示完整回复
```

---

## 七、API 接口一览

| 方法 | 路径 | 功能 | 所在文件 |
|------|------|------|----------|
| POST | `/api/chat` | 发送消息（支持 SSE 流式） | `api/chat.py` |
| GET | `/api/sessions` | 列出所有会话 | `api/sessions.py` |
| POST | `/api/sessions` | 创建新会话 | `api/sessions.py` |
| PUT | `/api/sessions/{id}` | 重命名会话 | `api/sessions.py` |
| DELETE | `/api/sessions/{id}` | 删除会话 | `api/sessions.py` |
| GET | `/api/sessions/{id}/messages` | 获取会话消息（含系统提示词） | `api/sessions.py` |
| GET | `/api/sessions/{id}/history` | 获取原始会话记录 | `api/sessions.py` |
| POST | `/api/sessions/{id}/generate-title` | AI 生成会话标题 | `api/sessions.py` |
| POST | `/api/sessions/{id}/compress` | 压缩对话历史 | `api/compress.py` |
| GET | `/api/files?path=...` | 读取文件 | `api/files.py` |
| POST | `/api/files` | 保存文件 | `api/files.py` |
| GET | `/api/skills` | 列出所有技能 | `api/files.py` |
| GET | `/api/tokens/session/{id}` | 计算会话 Token 数 | `api/tokens.py` |
| POST | `/api/tokens/files` | 计算文件 Token 数 | `api/tokens.py` |
| GET | `/api/config/rag-mode` | 获取 RAG 模式状态 | `api/config_api.py` |
| PUT | `/api/config/rag-mode` | 开启/关闭 RAG 模式 | `api/config_api.py` |
| GET | `/health` | 健康检查 | `app.py` |

---

## 八、关键技术栈

| 技术 | 用在哪 | 干什么 |
|------|--------|--------|
| **FastAPI** | `app.py`, `api/` | Web 框架，接收 HTTP 请求 |
| **LangChain** | `graph/agent.py`, `tools/` | Agent 框架，让 LLM 自主调用工具 |
| **LlamaIndex** | `memory_indexer.py`, `search_knowledge_tool.py` | 向量索引 & 语义搜索 |
| **tiktoken** | `api/tokens.py` | 计算 Token 数量 |
| **httpx** | `fetch_url_tool.py` | HTTP 客户端 |
| **html2text** | `fetch_url_tool.py` | HTML 转 Markdown |
| **PyYAML** | `skills_scanner.py` | 解析 SKILL.md 的 YAML 头部 |
| **Pydantic** | `api/*.py`, `tools/*.py` | 数据校验 |
| **python-dotenv** | `config.py` | 读取 `.env` 环境变量 |

---

## 九、三大设计理念

### 1. 文件即真相 (File-as-Truth)
- 不用数据库，所有数据都是本地文件
- 会话是 JSON 文件，记忆是 Markdown 文件，知识是 PDF/Excel
- 直接用文本编辑器就能查看和修改一切

### 2. 技能即插件 (Skills-as-Plugins)
- 技能用 Markdown 描述，不需要写代码
- 新增技能只需在 `skills/` 下创建文件夹 + `SKILL.md`
- 启动时自动扫描注册（详见 [SKILLS_SYSTEM.md](SKILLS_SYSTEM.md)）

### 3. 提示词可解释 (Prompt-as-Explainable)
- 系统提示词从多个 Markdown 文件动态拼装
- 每个组件有明确的职责（灵魂、身份、用户画像、记忆等）
- 修改任何一个文件，立刻影响 Agent 行为

---

## 十、文件之间的依赖关系

```
app.py
  ├── config.py (get_settings)
  ├── api/chat.py (agent_manager)
  ├── api/sessions.py (agent_manager, build_system_prompt)
  ├── api/files.py (agent_manager, memory_indexer, skills_scanner)
  ├── api/tokens.py (build_system_prompt, agent_manager)
  ├── api/compress.py (agent_manager)
  ├── api/config_api.py (runtime_config)
  ├── graph/memory_indexer.py (memory_indexer)
  ├── graph/memory_distiller.py (init_distiller)
  └── tools/skills_scanner.py (refresh_snapshot)

graph/agent.py (核心枢纽)
  ├── config.py (get_settings, runtime_config)
  ├── graph/prompt_builder.py (build_system_prompt)
  ├── graph/session_manager.py (SessionManager)
  ├── graph/memory_indexer.py (memory_indexer)
  └── tools/__init__.py (get_all_tools)

graph/prompt_builder.py
  └── config.py (get_settings)

graph/memory_distiller.py
  └── config.py (get_settings)

graph/memory_indexer.py
  └── config.py (get_settings)

tools/search_knowledge_tool.py
  └── config.py (get_settings)

tools/terminal_tool.py
  └── config.py (get_settings)
```

---

## 十一、常见问题

**Q: 改了 `.env` 文件，需要重启吗？**
A: 需要。配置在启动时加载，重启生效。

**Q: 改了 `workspace/SOUL.md`，需要重启吗？**
A: 不需要。`prompt_builder.py` 每次请求都会重新读取文件。

**Q: 改了 `memory/MEMORY.md`，需要重启吗？**
A: 不需要。`memory_indexer` 会检测文件 MD5 变化，自动重建索引。

**Q: 新增了一个技能，需要重启吗？**
A: 需要。技能在启动时扫描。通过 API 保存 skills 目录下的文件也会触发重新扫描。

**Q: Agent 怎么决定调用哪个工具？**
A: LangChain 的 Agent 机制。Agent 看到工具的名称和描述，根据用户的问题自主决策。

**Q: 前端怎么接收流式回复？**
A: 使用 SSE（Server-Sent Events）。后端逐个发送事件，前端用 `ReadableStream` 逐行解析。

---

## 十二、子模块详细文档

| 文档 | 内容 |
|------|------|
| [MEMORY_SYSTEM.md](MEMORY_SYSTEM.md) | 记忆系统详解：日记文件、蒸馏机制、RAG 索引 |
| [SKILLS_SYSTEM.md](SKILLS_SYSTEM.md) | 技能系统详解：技能注册、扫描器、各技能说明 |
