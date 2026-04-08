# 技能系统详解 (SKILLS_SYSTEM.md)

> Mini-OpenClaw 的技能插件系统：用 Markdown 描述 Agent 能力，自动扫描注册

---

## 一、核心理念

**技能 = 用 Markdown 描述的插件**。不需要写 Python 代码（但可以附带脚本），只需一个 `SKILL.md` 文件告诉 Agent "遇到某类问题时该怎么做"。

技能不是代码，而是**给 Agent 的指令手册**。Agent 读到技能描述后，自己决定如何组合现有工具来完成任务。

---

## 二、目录结构

```
backend/skills/
├── get_weather/
│   └── SKILL.md                    ← 天气查询技能
│
├── web-search/
│   ├── SKILL.md                    ← 网络搜索技能
│   └── scripts/
│       └── tavily_search.py        ← Tavily API 搜索脚本（203 行）
│
├── rag-skill/
│   ├── SKILL.md                    ← 知识库检索技能（337 行，最复杂的技能）
│   ├── scripts/
│   │   └── convert_pdf_to_images.py ← PDF 转图片工具
│   └── references/
│       ├── pdf_reading.md          ← PDF 处理方法指南（363 行）
│       ├── excel_reading.md        ← Excel 读取方法指南（73 行）
│       └── excel_analysis.md       ← Excel 分析方法指南（130 行）
│
└── retry-lesson-capture/
    └── SKILL.md                    ← 失败恢复经验沉淀技能
```

---

## 三、SKILL.md 文件格式

每个技能的核心是一个带 YAML 头部的 Markdown 文件：

```markdown
---
name: 技能名称
description: 技能描述（什么时候触发、核心能力）
---

# 技能标题

## 具体指令内容
...
```

**YAML 头部**（frontmatter）：
- `name`：技能名称，用于展示
- `description`：技能描述，告诉 Agent 什么时候该用这个技能

头部之后的 Markdown 正文是给 Agent 的详细指令，可以包含流程步骤、注意事项、示例等。

---

## 四、技能扫描与注册

### 4.1 扫描器代码（`tools/skills_scanner.py`）

```
启动时 app.py 调用 refresh_snapshot()
    │
    ▼
scan_skills(base_dir)
    │  扫描 skills/*/SKILL.md
    │  解析每个文件的 YAML 头部
    │  提取 name + description + path
    │
    ▼
build_snapshot(skills)
    │  生成 XML 格式的技能清单
    │
    ▼
refresh_snapshot(base_dir)
    │  写入 SKILLS_SNAPSHOT.md
    │
    ▼
SKILLS_SNAPSHOT.md 被拼入系统提示词
    Agent 看到技能清单，知道"我会什么"
```

### 4.2 SKILLS_SNAPSHOT.md 格式

```xml
<skills>
<skill name="天气查询" path="skills/get_weather/SKILL.md">
<description>查询指定城市的天气情况，并整理成适合直接回复用户的简洁结果。</description>
</skill>
<skill name="联网搜索" path="skills/web-search/SKILL.md">
<description>使用 Tavily 联网搜索最新信息...</description>
</skill>
...
</skills>
```

### 4.3 触发重新扫描的时机

| 时机 | 代码位置 | 说明 |
|------|---------|------|
| 服务启动 | `app.py:23` | `refresh_snapshot()` 无条件执行 |
| 前端保存技能文件 | `files.py:60` | 检测到 `skills/` 路径前缀时触发 |

---

## 五、各技能详解

### 5.1 天气查询（get_weather）

| 属性 | 值 |
|------|---|
| 名称 | 天气查询 |
| 触发 | 用户问天气 |
| 依赖 | 无额外依赖 |

**三级回退策略**：

```
1. Open-Meteo API（python_repl + requests） ← 优先，最稳定
2. wttr.in（python_repl + requests）         ← 备用
3. fetch_url / terminal curl                  ← 最后手段，可靠性低
```

包含 WMO 天气代码中文对照表（Open-Meteo 返回的数字编码 → 天气描述）。

### 5.2 联网搜索（web-search）

| 属性 | 值 |
|------|---|
| 名称 | 联网搜索 |
| 触发 | 用户要求搜索、查官网、核验事实、实时信息 |
| 依赖 | `TAVILY_API_KEY` 环境变量 |

**执行流程**：

```
1. 判断是否需要联网搜索
2. 压缩查询（≤400 字符），选择 topic（general/news/finance）
3. 调用 scripts/tavily_search.py
4. 过滤结果：不用第一条，优先权威来源，注意冲突
5. 输出结构化 Markdown（结论 + 证据 + 来源 URL + 时间）
```

**tavily_search.py** 是一个独立的 CLI 脚本（203 行），基于 httpx 调用 Tavily Search API，支持参数：
- `--query`（必填）、`--topic`、`--search-depth`、`--max-results`
- `--time-range`、`--include-domain`、`--exclude-domain`
- 输出结构化 JSON（title, url, score, published_date, content）

### 5.3 知识库检索（rag-skill / kb-retriever）

| 属性 | 值 |
|------|---|
| 名称 | kb-retriever |
| 触发 | 用户问知识库相关问题 |
| 依赖 | knowledge/ 目录下的文件 |
| 复杂度 | 最复杂的技能（337 行 SKILL.md） |

**核心原则：先学习，再处理**

```
遇到 PDF？ → 必须先读 references/pdf_reading.md
遇到 Excel？ → 必须先读 references/excel_reading.md + excel_analysis.md
```

**总体流程（6 步）**：

```
1. 理解用户需求 → 提取关键词、确定知识库根目录
2. 分层查看目录索引 data_structure.md → 找到相关文件
3. 学习文件处理方法 → 读 references/ 下的指南
4. 按文件类型处理和检索
5. 多轮迭代检索（最多 5 次）
6. 组织答案并溯源
```

**按文件类型的检索策略**：

| 文件类型 | 策略 |
|---------|------|
| Markdown/文本 | grep 定位 → 局部 Read |
| PDF | 必须先读 references → pdftotext/pdfplumber 提取 → grep 检索 |
| Excel | 必须先读 references → pandas read_excel(nrows=50) → 过滤聚合 |
| JSON | 先确认结构 → 字段级过滤（label/question/answer）→ 局部展开 |

**references 目录**：

| 文件 | 行数 | 内容 |
|------|------|------|
| `pdf_reading.md` | 363 | PDF 处理全指南：pdftotext、pdfplumber、pypdf、OCR |
| `excel_reading.md` | 73 | pandas 读取 Excel：sheet_name、nrows、usecols |
| `excel_analysis.md` | 130 | pandas 数据分析：GroupBy、过滤、透视表、统计 |

### 5.4 失败恢复经验沉淀（retry-lesson-capture）

| 属性 | 值 |
|------|---|
| 名称 | 失败恢复经验沉淀 |
| 触发 | 第一种方法失败，改用第二种方法成功 |
| 依赖 | 无 |

**触发条件**（三个条件全部满足）：
1. 第一种方法有明确的错误信息
2. 尝试了第二种方法
3. 第二种方法成功了，且有可复用的经验

**执行步骤**：

```
1. 确认"失败路径"和"成功路径"
2. 识别当前正在使用的 SKILL.md
3. 读取当前技能文件 + memory/MEMORY.md
4. 提取可复用经验（信号、替代方案、优先级、排查步骤）
5. 更新当前 SKILL.md（在相关步骤旁加经验）
6. 更新 MEMORY.md（跨任务的通用经验）
```

**写入原则**：
- 技能级别：任务/流程级经验（优先/备用顺序、常见失败信号）
- 记忆级别：跨任务价值（用户偏好、不稳定依赖、可靠方案）

---

## 六、技能与工具的关系

技能和工具是**互补关系**，不是替代关系：

```
技能（SKILL.md）        工具（tools/*.py）
    │                       │
    │ 告诉 Agent "怎么做"    │ 给 Agent "能做什么"
    │ 是指令手册             │ 是可调用的能力
    │                       │
    └───────┬───────────────┘
            │
            ▼
    Agent 组合使用：先读 SKILL.md 学习方法
    → 然后调用具体工具（python_repl、terminal 等）执行
```

**示例**：用户问"今天北京天气怎么样"
1. Agent 看到 SKILLS_SNAPSHOT 中有"天气查询"技能
2. Agent 读取 `skills/get_weather/SKILL.md`
3. 按技能指令，调用 `python_repl` 工具执行 `requests.get("Open-Meteo API")`
4. 格式化结果返回给用户

---

## 七、知识库检索的两条路径

知识库检索在本项目中有**两条独立路径**：

| 路径 | 代码位置 | 机制 | 能处理 PDF/Excel？ |
|------|---------|------|-------------------|
| `rag-skill` 技能 | `skills/rag-skill/SKILL.md` | Agent 读 SKILL.md → 组合基础工具手动检索 | 是（通过 python_repl） |
| `search_knowledge_base` 工具 | `tools/search_knowledge_tool.py` | LlamaIndex 向量索引 + 关键词搜索 | 否（read_text 读不出二进制） |

当前两者独立工作，Agent 可自行选择使用哪条路径。

---

## 八、如何创建新技能

在 `backend/skills/` 下创建新文件夹，添加 `SKILL.md`：

```
skills/
└── my-new-skill/
    └── SKILL.md
```

`SKILL.md` 模板：

```markdown
---
name: 技能名称
description: 什么时候用这个技能、核心能力描述
---

# 技能标题

## 使用场景
描述什么情况下应该使用这个技能。

## 执行步骤
1. 第一步
2. 第二步
...

## 注意事项
- 注意点1
- 注意点2
```

可选附加文件：
- `scripts/` — 辅助脚本（如 tavily_search.py）
- `references/` — 参考文档（如 pdf_reading.md）

创建后**重启服务器**，或通过 API 保存 skills 目录下的文件触发重新扫描。Agent 就能在 SKILLS_SNAPSHOT 中看到新技能了。

---

## 九、相关代码文件索引

| 文件 | 职责 | 行数 |
|------|------|------|
| `tools/skills_scanner.py` | 扫描 skills/ 目录，生成 SKILLS_SNAPSHOT.md | ~71 |
| `graph/prompt_builder.py` | 将 SKILLS_SNAPSHOT.md 拼入系统提示词 | ~47 |
| `skills/get_weather/SKILL.md` | 天气查询技能 | - |
| `skills/web-search/SKILL.md` | 网络搜索技能 | - |
| `skills/rag-skill/SKILL.md` | 知识库检索技能 | ~337 |
| `skills/retry-lesson-capture/SKILL.md` | 失败经验沉淀技能 | - |
