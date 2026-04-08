# 记忆系统详解 (MEMORY_SYSTEM.md)

> Mini-OpenClaw 的长期记忆系统：三层架构、自动写入、蒸馏合并、RAG 检索

---

## 一、总体架构

```
┌─────────────────────────────────────────────────────┐
│ 第一层：日记文件（Daily Notes）                       │
│                                                      │
│  memory/2026-04-08.md  ← Agent 对话中主动写入        │
│  memory/2026-04-09.md  ← 次日经验                    │
│  ...                                                 │
│                                                      │
│  生命周期：临时，会被蒸馏合并                         │
│ 是否进提示词：否                                      │
└──────────────────────────┬──────────────────────────┘
                           │ 蒸馏（日记超阈值时触发）
                           ▼
┌─────────────────────────────────────────────────────┐
│ 第二层：综合记忆（MEMORY.md）                         │
│                                                      │
│  memory/MEMORY.md                                    │
│  精炼后的经验教训、用户偏好、项目背景                  │
│                                                      │
│  生命周期：持久                                       │
│ 是否进提示词：是（每次对话全量加载到系统提示词）        │
└──────────────────────────┬──────────────────────────┘
                           │ RAG 模式（可选）
                           ▼
┌─────────────────────────────────────────────────────┐
│ 第三层：向量索引（storage/memory_index/）             │
│                                                      │
│  LlamaIndex VectorStoreIndex                         │
│  MEMORY.md → 切片(256字) → embedding → 向量索引      │
│                                                      │
│  RAG 模式开启时：MEMORY.md 不全量加载，改为检索注入    │
│  RAG 模式关闭时（默认）：索引存在但不被查询            │
└─────────────────────────────────────────────────────┘
```

---

## 二、日记文件层

### 2.1 写入方式

Agent 在对话中通过 `save_memory` 工具主动写入（`tools/save_memory_tool.py`）。

**触发时机**：Agent 自己判断什么时候值得记。AGENTS.md 中的 Memory 协议会引导 Agent：
- 发现重要经验、最佳实践
- 遇到失败并找到有效替代方案
- 用户明确说"记住这个"

### 2.2 日记文件格式

每日一个文件，路径：`memory/YYYY-MM-DD.md`

```markdown
# 2026-04-08 记忆日志

## 网络请求工具的可靠性
- 背景：用户要求抓取网页，fetch_url 多次超时
- 要点：python_repl + requests 是最可靠的网络请求方式
- 下次提示：优先使用 python_repl + requests，设置 timeout=15

## Excel 数据处理
- 背景：用户查询电商客户数
- 要点：pandas 读取 Excel 需要用 read_excel，不是 read_csv
- 下次提示：Excel 文件统一用 pandas.read_excel()
```

### 2.3 save_memory 工具参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `title` | str | 简短标题 |
| `background` | str | 什么场景下发现的 |
| `lesson` | str | 具体经验或事实 |
| `next_hint` | str | Agent 未来应该怎么做 |

### 2.4 写入逻辑

```python
# save_memory_tool.py 核心逻辑（简化）

today = date.today().isoformat()           # "2026-04-08"
daily_path = memory_dir / f"{today}.md"    # memory/2026-04-08.md

if daily_path.exists():
    # 追加到已有日记
    existing + entry → 写回
else:
    # 创建新日记文件
    "# {today} 记忆日志\n{entry}" → 写入
```

---

## 三、综合记忆层（MEMORY.md）

### 3.1 加载方式

**每次对话都全量加载**到系统提示词中（`prompt_builder.py`）。

```
系统提示词 = SKILLS_SNAPSHOT + SOUL + IDENTITY + USER + AGENTS + MEMORY.md(全文)
```

受 `component_char_limit` 限制（默认 20,000 字符），超长截断。

### 3.2 当前 MEMORY.md 内容结构

```markdown
# Long-term Memory

## 项目背景

## 经验教训

### YYYY-MM-DD：{标题}
- 问题/背景：...
- 有效方案/要点：...
- 下次提示：...

## 用户偏好

- 偏好1
- 偏好2
```

### 3.3 RAG 模式（可选）

用户可通过 `PUT /api/config/rag-mode` 开启，默认关闭。

| 模式 | MEMORY.md 加载方式 | 向量索引 |
|------|-------------------|---------|
| 关闭（默认） | 全文拼入系统提示词 | 不查询 |
| 开启 | 替换为提示语"记忆将动态注入" | 检索 top 3 片段注入对话历史 |

RAG 模式下的检索流程（`agent.py`）：
```python
retrievals = memory_indexer.retrieve(message, top_k=3)
# 检索结果作为一条 assistant 消息插入对话历史
augmented_history.append({
    "role": "assistant",
    "content": "[RAG retrieved memory context]\n1. ..."
})
```

### 3.4 用户画像和Agent行为规范的半自动更新

除了 MEMORY.md，Agent 还可以通过 `update_profile` 工具更新另外两个文件：

| 目标 | 文件 | 参数 |
|------|------|------|
| `target='user'` | `workspace/USER.md` | 更新用户偏好章节 |
| `target='agents'` | `workspace/AGENTS.md` | 更新工具使用协议等章节 |

`update_profile` 工具按 Markdown `##` 二级标题定位章节，替换该章节内容。如果章节不存在则追加到文件末尾。

---

## 四、蒸馏层

### 4.1 触发条件

`memory_distiller.py` 在以下任一条件满足时触发蒸馏：

| 条件 | 默认阈值 |
|------|---------|
| 日记文件总数 | > 7 个 |
| 日记文件总大小 | > 15,000 字节 |
| 用户手动触发 | - |

### 4.2 蒸馏流程

```
1. 读取所有日记文件（memory/YYYY-MM-DD.md，排除 MEMORY.md）
2. 读取现有 MEMORY.md
3. LLM 调用：合并同类、删除过时、保留精华，输出 ≤10000 字符
4. 写回 MEMORY.md
5. 删除已蒸馏的日记文件
```

### 4.3 蒸馏 LLM Prompt（核心部分）

```
你是一个记忆蒸馏助手。任务：将多天的记忆日记和现有综合记忆合并精炼。

规则：
1. 合并相同主题的条目（如多次关于"网络请求"的经验合并为一条）
2. 删除已过时或已被新经验取代的旧条目
3. 保留所有独特的、仍有价值的经验
4. 保留用户偏好部分不变（不做合并）
5. 输出控制在 10,000 字符以内
6. 保持 Markdown 格式，使用现有的结构
```

### 4.4 蒸馏调用入口

```python
# graph/memory_distiller.py

class MemoryDistiller:
    async def distill(self) -> dict | None:
        daily = self._daily_files()
        if not daily:
            return None
        # ... LLM 调用 + 写回 + 删除日记 ...
        return {"status": "ok", "archived_files": [...], "memory_size": 1234}
```

蒸馏器在 `app.py` 启动时初始化（`init_distiller`），目前需要手动调用或后续集成到自动流程中。

---

## 五、向量索引层（RAG）

### 5.1 索引构建（`memory_indexer.py`）

仅索引 `memory/MEMORY.md` 一个文件。

```
MEMORY.md 全文
    │
    ▼ SentenceSplitter(chunk_size=256, chunk_overlap=32)
    │
    ▼ Document(text=content, metadata={"source": "memory/MEMORY.md"})
    │
    ▼ OpenAIEmbedding (embedding_api_key, embedding_base_url, embedding_model)
    │
    ▼ VectorStoreIndex(nodes)
    │
    ▼ 持久化到 storage/memory_index/
```

### 5.2 索引触发时机

| 时机 | 代码位置 | 说明 |
|------|---------|------|
| 启动时 | `app.py:26` | `rebuild_index()` 无条件构建 |
| 前端保存 MEMORY.md | `files.py:58` | 检测文件名触发重建 |
| RAG 检索前 | `memory_indexer.py:117` | `_maybe_rebuild()` 检测 MD5 变化 |

### 5.3 前置条件

需要配置 `EMBEDDING_API_KEY`（在 `.env` 中）。未配置时 `_supports_embeddings()` 返回 False，索引不会被构建，RAG 检索返回空结果。

### 5.4 RAG 检索结果格式

```python
# memory_indexer.py retrieve() 返回
[
    {
        "text": "检索到的文本片段...",
        "score": 0.87,
        "source": "memory/MEMORY.md"
    },
    ...
]
```

---

## 六、文件目录结构

```
backend/memory/
├── MEMORY.md              ← 综合记忆（每次对话加载到提示词）
├── 2026-04-08.md          ← 日记文件（临时，会被蒸馏）
├── 2026-04-09.md
└── ...

backend/storage/memory_index/
├── docstore.json          ← LlamaIndex 文档存储
├── default__vector_store.json  ← 向量索引
└── meta.json              ← MD5 指纹（用于检测 MEMORY.md 变化）
```

---

## 七、各文件更新方式总结

| 文件 | 自动更新？ | 更新方式 |
|------|-----------|---------|
| `memory/MEMORY.md` | 半自动 | Agent 通过蒸馏合并日记；用户也可手动编辑 |
| `memory/YYYY-MM-DD.md` | Agent 写入 | `save_memory` 工具追加 |
| `workspace/USER.md` | 半自动 | Agent 通过 `update_profile` 更新章节 |
| `workspace/AGENTS.md` | 半自动 | Agent 通过 `update_profile` 更新章节 |
| `workspace/SOUL.md` | **仅手动** | 用户编辑，Agent 不会修改 |
| `workspace/IDENTITY.md` | **仅手动** | 用户编辑，Agent 不会修改 |
| `SKILLS_SNAPSHOT.md` | **全自动** | 启动时和技能变更时自动生成 |
| `storage/memory_index/` | **全自动** | MEMORY.md 变化时自动重建 |

---

## 八、相关代码文件索引

| 文件 | 职责 | 行数 |
|------|------|------|
| `tools/save_memory_tool.py` | Agent 工具：写日记文件 | ~73 |
| `tools/update_profile_tool.py` | Agent 工具：更新 USER/AGENTS | ~91 |
| `graph/memory_distiller.py` | 蒸馏管理器 | ~132 |
| `graph/memory_indexer.py` | RAG 向量索引 | ~148 |
| `graph/prompt_builder.py` | 系统提示词组装（含 MEMORY.md 加载） | ~47 |
| `graph/agent.py` | RAG 检索注入逻辑 | ~230 |
| `config.py` | RAG 开关、embedding 配置 | ~213 |
| `api/config_api.py` | RAG 模式 API 接口 | ~24 |
