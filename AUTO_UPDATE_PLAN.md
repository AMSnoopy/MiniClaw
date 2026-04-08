# MD 文件自动更新规划文档

> 参考 OpenClaw 的 `runMemoryFlushIfNeeded` 机制，为 miniclaw-langchain 设计 MD 文件自动更新方案

---

## 一、现状分析

### 1.1 六个 MD 文件的当前状态

| 文件 | 路径 | 当前更新方式 | 作用 |
|------|------|-------------|------|
| `SKILLS_SNAPSHOT.md` | 后端根目录 | **已自动生成** | 技能清单，启动时和技能变更时自动扫描生成 |
| `SOUL.md` | `workspace/` | 手动编辑 | Agent 灵魂/价值观/风格 |
| `IDENTITY.md` | `workspace/` | 手动编辑 | Agent 身份信息 |
| `USER.md` | `workspace/` | 手动编辑 | 用户画像和偏好 |
| `AGENTS.md` | `workspace/` | 手动编辑 | Agent 行为规范 |
| `MEMORY.md` | `memory/` | 手动编辑 | 长期记忆（经验教训、用户偏好） |

### 1.2 核心问题

1. **Agent 无法真正"记住"** — 对话中的经验教训不会自动写入 MEMORY.md
2. **用户画像不会进化** — USER.md 不会根据对话自动更新
3. **Agent 行为不会自优化** — AGENTS.md 中的工具使用协议不会根据实际经验调整
4. **压缩摘要与记忆断裂** — compress 功能生成的摘要只存在 session JSON 中，不回写 MEMORY.md

---

## 二、OpenClaw 的思路（参考）

OpenClaw 的核心机制是 **`runMemoryFlushIfNeeded`**：

1. **压缩触发写入** — 当会话接近上下文限制时，Agent 执行一轮静默 turn，主动将重要信息写入 `memory/YYYY-MM-DD.md` 日记文件
2. **日记 → 综合记忆** — 定期（heartbeat 或手动）将日记文件蒸馏到 `MEMORY.md`
3. **Agent 自主决策** — Agent 自己判断哪些信息值得记住，而不是机械地全量保存

核心设计理念：**让 Agent 自己决定记什么，而不是开发者硬编码规则**。

---

## 三、MEMORY.md 大小控制方案（日记 + 蒸馏）

### 3.1 核心思路：写入和加载解耦

```
┌─────────────────────────────────────────────────────┐
│ 写入层：日记文件（随便写，不怕大）                     │
│                                                      │
│  memory/2026-04-08.md  ← Agent 对话中写入经验        │
│  memory/2026-04-09.md  ← 次日对话的经验               │
│  memory/2026-04-10.md  ← 又一天的经验                 │
│  ...                                                 │
│                                                      │
│  特点：不进系统提示词，大小无限制                       │
└──────────────────────────┬──────────────────────────┘
                           │
                           │ 蒸馏触发条件：
                           │  - 日记文件总大小 > 阈值（如 15,000 字符）
                           │  - 或日记文件数量 > N（如 7 个）
                           │  - 或用户手动触发
                           ▼
┌─────────────────────────────────────────────────────┐
│ 蒸馏层：LLM 合并精炼                                  │
│                                                      │
│  输入：所有日记文件 + 现有 MEMORY.md                   │
│  LLM 任务：合并同类、删除过时、保留精华                 │
│  输出：精炼后的 MEMORY.md（控制在 10,000 字符内）      │
│                                                      │
│  蒸馏后：删除已处理的日记文件                          │
└──────────────────────────┬──────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────┐
│ 加载层：MEMORY.md（始终精炼）                          │
│                                                      │
│  每次对话全量加载到系统提示词                           │
│  大小可控（蒸馏保证不超限）                             │
│  component_char_limit 兜底截断（防意外）               │
└─────────────────────────────────────────────────────┘
```

### 3.2 文件目录结构

```
backend/memory/
├── MEMORY.md              ← 综合记忆（进系统提示词，始终精炼）
├── 2026-04-08.md          ← 日记文件（Agent 写入的第一落点）
├── 2026-04-09.md
└── 2026-04-10.md
```

### 3.3 日记文件格式

每条记录追加到当日文件末尾：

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

### 3.4 蒸馏触发机制

```python
# graph/memory_distiller.py（新增模块）

class MemoryDistiller:
    def __init__(self, base_dir: Path):
        self.memory_dir = base_dir / "memory"
        self.memory_path = self.memory_dir / "MEMORY.md"

    def needs_distillation(self) -> bool:
        """判断是否需要蒸馏"""
        # 条件 1：日记文件总大小超过阈值
        total_size = sum(
            f.stat().st_size
            for f in self.memory_dir.glob("*.md")
            if f.name != "MEMORY.md"
        )
        if total_size > 15000:  # 15KB
            return True

        # 条件 2：日记文件数量超过阈值
        daily_files = [
            f for f in self.memory_dir.glob("*.md")
            if f.name != "MEMORY.md"
        ]
        if len(daily_files) > 7:
            return True

        return False

    async def distill(self) -> None:
        """执行蒸馏：合并日记 → 精炼 MEMORY.md"""
        if not self.needs_distillation():
            return

        # 1. 读取所有日记文件
        # 2. 读取现有 MEMORY.md
        # 3. LLM 调用：合并同类、删除过时、保留精华，输出 ≤10000 字符
        # 4. 写回 MEMORY.md
        # 5. 删除已蒸馏的日记文件
```

### 3.5 蒸馏 LLM Prompt

```
你是一个记忆蒸馏助手。任务：将多天的记忆日记和现有综合记忆合并精炼。

规则：
1. 合并相同主题的条目（如多次关于"网络请求"的经验 → 合并为一条）
2. 删除已过时或已被新经验取代的旧条目
3. 保留所有独特的、仍有价值的经验
4. 保留用户偏好部分不变（不做合并）
5. 输出控制在 10,000 字符以内
6. 保持 Markdown 格式，使用现有的 MEMORY.md 结构

现有 MEMORY.md 内容：
{现有记忆内容}

日记文件内容：
{所有日记文件内容}

请输出精炼后的完整 MEMORY.md 内容。
```

### 3.6 与现有功能的关系

| 现有功能 | 变化 |
|---------|------|
| `prompt_builder.py` | 不变 |
| `memory_indexer.py` | 保留，RAG 模式下仍用于向量检索 |
| `rag_mode` 开关 | **保留**，用户可自行选择全量加载或 RAG 检索 |
| `search_knowledge_tool.py` | 精简为 `memory_indexer` 的工具壳，删除冗余 `KnowledgeIndex` |
| 新增 `memory_distiller.py` | 蒸馏管理器 |
| 新增 `save_memory` 工具 | Agent 写入日记文件 |

---

## 四、设计方案

### 3.1 总体架构

```
用户发消息
    │
    ▼
Agent 对话（现有流程不变）
    │
    ▼
对话结束（done 事件）
    │
    ▼
┌─────────────────────────────────┐
│     MemoryFlushManager          │  ← 新增模块
│                                 │
│  1. 判断是否需要 flush          │
│     - 对话轮数 ≥ N 轮？         │
│     - 用户显式要求？            │
│     - 压缩触发？                │
│                                 │
│  2. 执行静默 LLM 调用           │
│     把本次对话发给 LLM           │
│     让它生成"值得记住的内容"     │
│                                 │
│  3. 写入对应 MD 文件             │
│     - MEMORY.md  → 经验教训      │
│     - USER.md    → 用户偏好变化   │
│     - AGENTS.md  → 行为规范更新   │
│     - SOUL/IDENTITY → 不自动更新  │
│                                 │
│  4. 触发副作用                   │
│     - rebuild_index()            │
│     - SSE 通知前端刷新           │
└─────────────────────────────────┘
```

### 3.2 各文件更新策略

#### MEMORY.md — 自动更新（核心）

**触发条件**：
- 每轮对话结束时（可配置最小轮数阈值，如 ≥3 轮）
- 会话压缩时
- 用户显式说"记住这个"

**更新方式**：
- Agent 调用新工具 `save_memory`，将结构化内容**追加**到 MEMORY.md
- 追加格式：

```markdown
### YYYY-MM-DD：{简短标题}

- 背景：{什么场景下发现的}
- 要点：{具体经验/事实}
- 下次提示：{Agent 未来应该怎么做}
```

**不覆盖已有内容**，只追加。过长的记忆由用户手动清理或后续实现自动蒸馏。

#### USER.md — 半自动更新

**触发条件**：
- 用户明确表达了偏好（"我喜欢..."、"不要..."、"以后请..."）
- Agent 通过对话推断出新的用户特征

**更新方式**：
- Agent 调用新工具 `update_profile`，更新 USER.md 的对应段落
- 使用 LLM 先读取现有 USER.md，再生成差异更新，保持格式一致

#### AGENTS.md — 半自动更新

**触发条件**：
- 工具使用中发现了新的最佳实践（类似现有的 retry-lesson-capture 技能思路）
- 用户纠正了 Agent 的行为

**更新方式**：
- Agent 调用 `update_profile`（复用同一个工具），传入目标文件路径
- 在"工具使用协议"或"Memory 协议"部分追加新条目

#### SOUL.md / IDENTITY.md — 不自动更新

这两个文件定义 Agent 的核心人格和价值观，应该**始终由用户手动编辑**。自动修改可能导致人格漂移。

---

## 四、技术实现方案

### 4.1 新增文件

```
backend/
├── tools/
│   ├── save_memory_tool.py     ← 新增：Agent 写记忆的工具
│   └── update_profile_tool.py  ← 新增：Agent 更新用户画像/行为规范的工具
├── graph/
│   └── memory_flush.py         ← 新增：MemoryFlush 管理器
```

### 4.2 新工具：`save_memory`

```python
# tools/save_memory_tool.py
# Agent 在对话中可调用的工具，将经验教训追加到 MEMORY.md

class SaveMemoryInput(BaseModel):
    title: str = Field(description="简短标题，如'网络请求工具的可靠性'")
    background: str = Field(description="什么场景下发现的")
    lesson: str = Field(description="具体经验/事实")
    next_hint: str = Field(description="Agent 未来应该怎么做")

class SaveMemoryTool(BaseTool):
    name = "save_memory"
    description = "将对话中的经验教训保存到长期记忆"
    args_schema = SaveMemoryInput

    def _run(self, title, background, lesson, next_hint):
        # 1. 读取现有 MEMORY.md
        # 2. 追加新条目（带日期）
        # 3. 触发 memory_indexer.rebuild_index()
        # 4. 返回确认信息
```

### 4.3 新工具：`update_profile`

```python
# tools/update_profile_tool.py
# Agent 更新 USER.md 或 AGENTS.md 的工具

class UpdateProfileInput(BaseModel):
    target: str = Field(description="要更新的文件: 'user' 或 'agents'")
    section: str = Field(description="要更新的章节标题")
    content: str = Field(description="新的内容（会替换该章节下的内容）")

class UpdateProfileTool(BaseTool):
    name = "update_profile"
    description = "更新用户画像(USER.md)或行为规范(AGENTS.md)的指定章节"
    args_schema = UpdateProfileInput

    def _run(self, target, section, content):
        # 1. 读取目标文件
        # 2. 找到对应章节（## section）
        # 3. 替换该章节内容（到下一个 ## 或文件末尾）
        # 4. 写回文件
        # 5. 返回确认信息
```

### 4.4 MemoryFlush 管理器

```python
# graph/memory_flush.py
# 对话结束后的自动 flush 机制

class MemoryFlushManager:
    def __init__(self, agent_manager):
        self.agent_manager = agent_manager

    async def flush_if_needed(self, messages: list[dict], force: bool = False):
        """判断是否需要 flush，如果需要则执行"""
        if not force and len(messages) < 6:  # 至少 3 轮对话
            return

        # 静默 LLM 调用：分析对话，提取值得记住的内容
        prompt = """分析以下对话，提取值得长期记住的信息。
        输出 JSON 格式：
        {
            "memory_items": [{"title": "...", "background": "...", "lesson": "...", "next_hint": "..."}],
            "profile_updates": [{"target": "user", "section": "...", "content": "..."}],
            "agents_updates": [{"target": "agents", "section": "...", "content": "..."}]
        }
        如果没有值得记住的内容，返回空数组。"""

        # 调用 LLM
        # 解析结果
        # 调用 save_memory_tool 和 update_profile_tool 的内部方法
```

### 4.5 集成点

#### 在 `api/chat.py` 中集成

```python
# api/chat.py 的 event_generator() 中
# 在 yield done 事件之后，后台触发 flush

if event_type == "done":
    # ... 现有的 save_message 逻辑 ...

    # 新增：后台触发 memory flush（不阻塞 SSE 流）
    asyncio.create_task(
        memory_flush_manager.flush_if_needed(
            messages=segments  # 本次对话的所有消息
        )
    )
```

#### 在 `api/compress.py` 中集成

```python
# api/compress.py 的 compress_session() 中
# 在压缩前先触发 flush

@router.post("/sessions/{session_id}/compress")
async def compress_session(session_id: str):
    record = session_manager.get_history(session_id)
    messages = record.get("messages", [])

    # 新增：压缩前先 flush 记忆
    await memory_flush_manager.flush_if_needed(messages, force=True)

    # ... 现有的压缩逻辑 ...
```

#### 在 `tools/__init__.py` 中注册新工具

```python
def get_all_tools(base_dir: Path) -> list[BaseTool]:
    return [
        TerminalTool(root_dir=base_dir),
        PythonReplTool(root_dir=base_dir),
        FetchURLTool(),
        ReadFileTool(root_dir=base_dir),
        SearchKnowledgeBaseTool(root_dir=base_dir),
        SaveMemoryTool(root_dir=base_dir),       # 新增
        UpdateProfileTool(root_dir=base_dir),     # 新增
    ]
```

### 4.6 AGENTS.md 更新

需要在 `workspace/AGENTS.md` 中添加新工具的使用说明：

```markdown
## Memory 协议

- `memory/MEMORY.md` 是长期记忆主文件。
- **新增**：对话中发现重要经验时，主动调用 `save_memory` 工具保存。
- **新增**：发现用户偏好变化时，主动调用 `update_profile` 更新 USER.md。
- **新增**：发现工具使用最佳实践时，主动调用 `update_profile` 更新 AGENTS.md。
- 开启 RAG 模式时，不直接把完整记忆拼进系统提示，而是动态检索相关片段。
```

---

## 五、实现优先级

分三个阶段实现：

### 阶段 1：工具层（让 Agent 能写文件）
- [ ] 实现 `save_memory_tool.py` — Agent 可主动保存记忆
- [ ] 实现 `update_profile_tool.py` — Agent 可更新 USER.md / AGENTS.md
- [ ] 注册到 `tools/__init__.py`
- [ ] 更新 `AGENTS.md` 添加工具使用说明
- [ ] 更新 `SKILLS_SNAPSHOT.md`（自动）
- [ ] 测试：Agent 在对话中能主动调用这些工具

### 阶段 2：自动 Flush（对话结束自动触发）
- [ ] 实现 `memory_flush.py` — MemoryFlush 管理器
- [ ] 在 `api/chat.py` 的 done 事件后集成
- [ ] 在 `api/compress.py` 的压缩前集成
- [ ] 测试：对话结束后自动提取记忆

### 阶段 3：蒸馏与治理（长期维护）
- [ ] 实现 MEMORY.md 自动蒸馏（超过一定条数时，让 LLM 合并/精简旧条目）
- [ ] 实现日记文件系统（`memory/YYYY-MM-DD.md`，每日一个文件）
- [ ] 前端通知：当文件被自动更新时，SSE 推送事件通知前端刷新编辑器
- [ ] 配置化：通过 `.env` 或前端开关控制自动 flush 的触发条件

---

## 六、风险与注意事项

### 6.1 记忆污染
- **风险**：Agent 可能保存错误或低价值信息
- **对策**：save_memory 的 prompt 中强调"只保存确定有价值的信息"，用户可手动清理

### 6.2 Token 开销
- **风险**：自动 flush 需要额外 LLM 调用，增加 API 成本
- **对策**：阶段 1 用 Agent 主动调工具（无额外开销），阶段 2 的 flush 可配置开关

### 6.3 人格漂移
- **风险**：如果自动更新 SOUL.md，Agent 人格可能逐渐走样
- **对策**：SOUL.md 和 IDENTITY.md 明确不自动更新

### 6.4 并发写入
- **风险**：多个请求同时写同一个 MD 文件
- **对策**：使用 asyncio.Lock 或文件锁保护写入操作

### 6.5 文件大小膨胀
- **风险**：MEMORY.md 无限增长，撑爆上下文窗口
- **对策**：已有 `component_char_limit` 截断机制；阶段 3 的蒸馏功能解决根本问题

---

## 七、与现有功能的协同

```
                    ┌──────────────┐
                    │  用户对话     │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │ Agent 对话    │ ← 现有流程
                    │ (agent.py)    │
                    └──────┬───────┘
                           │
                 ┌─────────┼─────────┐
                 │         │         │
          ┌──────▼──┐ ┌───▼────┐ ┌──▼──────────┐
          │ 工具调用  │ │ 压缩   │ │ done 事件    │
          │ (主动保存)│ │ (触发) │ │ (后台flush) │
          └──────┬──┘ └───┬────┘ └──┬──────────┘
                 │        │         │
                 └─────────┼─────────┘
                           │
                    ┌──────▼───────┐
                    │ 写入 MD 文件  │ ← 阶段1: Agent主动调工具
                    │              │ ← 阶段2: 自动flush
                    └──────┬───────┘
                           │
                 ┌─────────┼─────────┐
                 │         │         │
          ┌──────▼──┐ ┌───▼────┐ ┌──▼──────────┐
          │MEMORY.md│ │USER.md │ │ AGENTS.md    │
          │ 追加条目 │ │更新章节│ │ 追加最佳实践 │
          └──────┬──┘ └───┬────┘ └──┬──────────┘
                 │        │         │
                 └─────────┼─────────┘
                           │
                    ┌──────▼───────┐
                    │ rebuild_index│ ← 自动触发
                    │ (RAG 重建)   │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │ 下次对话生效  │
                    └──────────────┘
```
