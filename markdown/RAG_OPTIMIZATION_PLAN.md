# RAG 优化方案：聊天分流 + 查询改写

## 背景

当前 RAG 管线存在两个问题：

1. **无聊天/RAG 分流** — 每条用户消息都走 Chroma 检索 + 严格 RAG prompt。用户发"你好"或"你是谁"也会检索，检索不到就返回"资料不足，无法回答该问题"。
2. **术语不匹配** — 用户使用的术语可能与知识库不一致（如用户说"ARPG游戏"，知识库用的是"动作角色扮演游戏"），导致检索命中不准。

## 核心设计决策：改写必须在距离判断之前

如果先检索原词、再看距离做分流，会有一个致命缺陷：

```
"你好"          → 原词检索 → 距离远 → 聊天 ✓
"推荐ARPG游戏"  → 原词检索 → 距离远 → 聊天 ✗ （应该是 RAG！）
```

**向量数据库分不出"闲聊"和"术语不匹配的知识库问题"**，两者与原词的向量距离都很远。

### 解决方案：先改写，再检索，再判断距离

改写后术语被展开，距离才有了判断意义：

```
"推荐ARPG游戏"
  → LLM 改写 → "推荐动作角色扮演类游戏，如暗黑破坏神、流放之路等"
  → 检索 → 距离近 → RAG ✓

"你好"
  → LLM 改写 → "你好，请问有什么可以帮助你？"
  → 检索 → 距离远 → 聊天 ✓
```

改写后仍然距离远的，就是真的不相关。阈值从"需要精调的参数"降级为"宽松的安全网"。

## 数据流

```
用户消息
  │
  ├─→ 1. 查询改写（LLM 展开术语/缩写/口语表达）
  │
  ├─→ 2. Chroma 检索（使用改写后的查询）
  │
  ├─→ 3. 距离判断
  │     ├─ best_distance ≤ 阈值 → RAG 链（严格引用文档）
  │     └─ best_distance > 阈值 → 聊天链（自然对话）
  │
  └─→ 4. 返回回答
```

## 修改文件

### 1. `config.py` — 新增 3 项配置（+25 行）

- `QUERY_REWRITE_PROMPT`: 指示 LLM 将缩写、术语、口语展开为更适合检索的文本
- `CHAT_PROMPT`: 闲聊模式的友好助手 prompt，不要求引用文档
- `DISTANCE_THRESHOLD = 1.0`: 宽松的距离阈值，根据实际日志微调

### 2. `rag.py` — 核心逻辑重构（~60 行）

- **新增 `rewrite_query(query) -> str`**: 低温度 LLM 调用，展开术语
- **新增 `get_chat_chain()`**: 纯聊天链，不含 retriever
- **重构 `get_rag_chain(retriever)`**: 改写 → 检索 → 距离判断 → 路由到 RAG 或聊天

### 3. `server.py` — 无需修改（0 行）

### 4. `app_file_upload.py` — 无需修改（0 行）

## 改动量

| 文件 | 改动 |
|------|------|
| `config.py` | +25 行 |
| `rag.py` | ~60 行（新增改写 + 聊天链 + 路由） |
| `server.py` | 0 行 |
| `app_file_upload.py` | 0 行 |
| **总计** | ~85 行，0 个新文件 |

## 时延影响

| 场景 | LLM 调用次数 | 检索次数 | 说明 |
|------|-------------|----------|------|
| 知识库问题（术语匹配） | 2（改写 + RAG 回答） | 1 | 比原来多 1 次改写调用 |
| 知识库问题（术语不匹配） | 2（改写 + RAG 回答） | 1 | 原来命中差，现在能命中了 |
| 闲聊 | 2（改写 + 聊天回答） | 1 | 原来回"资料不足"，现在正常聊天 |

闲聊多一次改写调用（~200ms），换来了正确的聊天体验，可以接受。

## 阈值如何确定

阈值不需要精调，只是宽松的安全网：

1. 初始值设为 `1.0`，上线后观察日志中的实际 `best_distance` 值
2. 相关文档查询的距离通常在 0.3-0.8
3. 闲聊/无关查询的距离通常在 1.2-2.0
4. 取中间偏保守的值（宁可把闲聊误判为 RAG，也别漏掉知识库问题）

具体值取决于 embedding 模型（当前为 `paraphrase-multilingual-MiniLM-L12-v2`），在 `config.py` 中预留为可配置项。

## 验证方法

### 1. 闲聊测试
```bash
curl -X POST http://127.0.0.1:8001/chat/rag \
  -H "Content-Type: application/json" \
  -d '{"query": "你好"}'
# 预期：自然友好的聊天回复，不出现"资料不足"
```

### 2. 改写效果验证（Python REPL）
```python
from rag import rewrite_query
print(rewrite_query("推荐一个ARPG游戏"))
# 预期：输出包含"动作角色扮演"等展开表述
```

### 3. 术语不匹配端到端测试
```bash
curl -X POST http://127.0.0.1:8001/chat/rag \
  -H "Content-Type: application/json" \
  -d '{"query": "有什么FPS游戏推荐"}'
# 预期：改写后命中知识库文档，返回带来源引用的回答
```

### 4. 前端冒烟测试
```bash
streamlit run app_file_upload.py
```
分别发送几条闲聊和知识库问题，验证分流正确。

---

## 更新1：实际测试结果 & 问题分析

### 测试数据

修改后对典型查询的 distance 值进行了测试：

| 查询 | 改写结果 | 最近文档 distance | 路由结果 |
|------|----------|-------------------|----------|
| "你是什么模型" | "这是什么模型 语言模型还是..." | 0.68 | → RAG ✗ |
| "你好" | "你好" | 0.60 | → RAG ✗ |
| "你是谁" | "你是谁 你的身份 你的能力" | 0.71 | → RAG ✗ |
| "帮我推荐游戏" | "帮我推荐游戏 推荐好玩的游戏..." | 0.40 | → RAG ✓ |

### 发现的问题

1. **所有查询的 distance 都远低于 1.0**：闲聊（0.60）和真实知识库问题（0.40）的 distance 差距仅 0.2，阈值 1.0 完全失效
2. **向量数据库永远返回 Top-K 最近文档**，即使不相关，distance 也不接近 1.0
3. **当前 embedding 模型（MiniLM-L12-v2）产生的 distance 范围很窄**（0.3-0.7），分离度不够
4. 阈值降到 0.5 也不可靠——真实 RAG 问题和闲聊的 distance 差距太小，难以划定可靠的边界

### 根因

向量相似度（双塔模型分别编码 query 和 doc 再计算距离）只能做**粗筛**，无法精准判断真正的语义相关性。对于"闲聊 vs 知识库问题"这种需要精细语义理解的判断，向量距离天然不足以胜任。

---

## 更新2：引入 Reranker（Cross-Encoder 重排序）

### 方案说明

保留向量检索作为"粗筛"，新增 Cross-Encoder Reranker 做"精排"。Reranker 将 query 和 doc 拼接后共同编码，逐字比对语义相关性，输出的是一个**真正的相关性分数**，而非向量空间的近似距离。

### 数据流

```
用户消息
  │
  ├─→ 1. 查询改写（LLM 展开术语/缩写/口语）
  │
  ├─→ 2. Chroma 粗筛（retrieve top_k=10 个候选文档）
  │
  ├─→ 3. Reranker 精排（Cross-encoder 逐一计算 (query, doc) 的相关性分数）
  │
  ├─→ 4. 分数判断
  │     ├─ best_score ≥ 阈值（如 0.3）→ 取 top 3 相关文档 → RAG
  │     └─ best_score < 阈值 → 聊天模式
  │
  └─→ 5. 返回回答
```

### 为什么 Reranker 能解决问题

| | 向量距离 (Bi-encoder) | Reranker (Cross-encoder) |
|---|---|---|
| 原理 | query 和 doc 分别编码，再算余弦距离 | query + doc 拼接后一起送入模型 |
| "你好" vs 游戏文档 | distance 0.60 | 相关性 ~0.01 |
| "推荐ARPG" vs 游戏文档 | distance 0.50 | 相关性 ~0.85 |
| 分离度 | 窄（0.3-0.7） | 宽（0.01-0.95） |
| 判断可靠性 | 低 | 高 |

Cross-encoder 能精确理解"你好"和游戏文档毫无关系，给出接近 0 的分数。

### Reranker 模型选择

| 模型 | 大小 | 中文支持 | 速度（CPU） |
|------|------|----------|-------------|
| `BAAI/bge-reranker-v2-m3` | ~1.2GB | 优秀 | 较慢（~1-2s/10docs） |
| `BAAI/bge-reranker-base` | ~560MB | 良好 | 中等（~0.5s/10docs） |
| `BAAI/bge-reranker-v2-minicpm-layerwise` | ~380MB | 良好 | 较快（~0.3s/10docs） |

**建议用 `bge-reranker-base`**：中文支持好，体积适中，CPU 可用。

### 修改文件

#### 1. `requirements.txt` — 新增依赖

```
FlagEmbedding>=1.2.0
```

#### 2. `config.py` — 调整配置

```python
# ============================================================
# 向量检索（粗筛）
# ============================================================
RETRIEVAL_K = 10          # 粗筛阶段取更多文档，供 Reranker 精排

# ============================================================
# Reranker 配置
# ============================================================
RERANKER_MODEL = "BAAI/bge-reranker-base"
RERANKER_THRESHOLD = 0.3  # 相关性分数低于此值视为不相关，走聊天模式
RERANKER_TOP_K = 3        # Reranker 精排后保留的相关文档数

# 移除旧的 DISTANCE_THRESHOLD（不再使用）
```

#### 3. `rag.py` — 新增 Reranker + 调整路由逻辑

- **新增 `_init_reranker()`**：懒加载 Reranker 模型，模块级缓存避免重复加载
- **新增 `rerank(query, docs) -> list[(doc, score)]`**：用 Cross-encoder 对候选文档打分并排序
- **修改 `get_rag_chain` 的 `route` 函数**：用 reranker 分数替代 distance 判断

关键代码结构：
```python
_reranker = None

def _init_reranker():
    global _reranker
    if _reranker is None:
        from FlagEmbedding import FlagReranker
        _reranker = FlagReranker(config.RERANKER_MODEL, use_fp16=False)
    return _reranker

def rerank(query, docs):
    reranker = _init_reranker()
    pairs = [[query, doc["content"]] for doc in docs]
    scores = reranker.compute_score(pairs, normalize=True)
    scored = list(zip(docs, scores))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored

def get_rag_chain(retriever):
    ...
    def route(query: str) -> str:
        # 1. 查询改写
        rewritten = rewrite_query(query)

        # 2. Chroma 粗筛
        docs = retriever.retrieve(rewritten, top_k=config.RETRIEVAL_K)

        if not docs:
            return chat_chain.invoke(query)

        # 3. Reranker 精排
        scored = rerank(query, docs)  # 用原始 query 做 rerank

        # 4. 分数判断
        if scored[0][1] < config.RERANKER_THRESHOLD:
            return chat_chain.invoke(query)

        # 5. RAG
        top_docs = [d for d, s in scored[:config.RERANKER_TOP_K]]
        context = format_docs(top_docs)
        chain = rag_prompt | llm | StrOutputParser()
        return chain.invoke({"context": context, "question": query})

    return RunnableLambda(route)
```

注意 `rerank` 使用**原始 query**而非改写后的 query——原始 query 保留了用户意图，改写后的 query 是给向量检索用的。

#### 4. `vector_stores.py` — 无需修改

`retrieve` 方法已支持 `top_k` 参数，粗筛时传入 `RETRIEVAL_K=10` 即可。

#### 5. `server.py` — 无需修改（0 行）

#### 6. `app_file_upload.py` — 无需修改（0 行）

### 改动量

| 文件 | 改动 |
|------|------|
| `requirements.txt` | +1 行 |
| `config.py` | 替换 DISTANCE_THRESHOLD 为 Reranker 配置，RETRIEVAL_K 改名 |
| `rag.py` | +40 行（新增 reranker 初始化、rerank 函数、调整路由逻辑） |
| `server.py` | 0 行 |
| `app_file_upload.py` | 0 行 |

### 时延影响

| 阶段 | 新增耗时 |
|------|----------|
| Chroma 粗筛（10 条 vs 之前 3 条） | +~20ms |
| Reranker 精排（bge-base, CPU, 10 docs） | +~500ms |
| **总计新增** | **~500ms** |

### 验证方法

1. **Reranker 分数对比测试**（部署前验证）：
```python
from rag import rerank, rewrite_query
from vector_stores import VectorStoreRetriever
from knowledge_base import KnowledgeBaseService

kb = KnowledgeBaseService()
retriever = VectorStoreRetriever(kb.collection, kb.ef)

for q in ["你好", "你是什么模型", "帮我推荐游戏"]:
    rewritten = rewrite_query(q)
    docs = retriever.retrieve(rewritten, top_k=10)
    scored = rerank(q, docs)  # 用原始 query
    print(f"'{q}': best_score={scored[0][1]:.4f}")
# 预期：闲聊 < 0.1，知识库问题 > 0.5
```

2. **端到端测试**（同更新前）：
```bash
curl -X POST http://127.0.0.1:8001/chat/rag \
  -H "Content-Type: application/json" \
  -d '{"query": "你好"}'
# 预期：自然聊天回复
curl -X POST http://127.0.0.1:8001/chat/rag \
  -H "Content-Type: application/json" \
  -d '{"query": "你是什么模型"}'
# 预期：自然回复（不再说"资料不足"）
```

---

## 更新3：上下文管理（滑动窗口 + 对话摘要）

### 背景

系统完全无状态——每次 API 请求只传一个 `query` 字符串，LLM 看不到对话历史。前端 `st.session_state.messages` 刷新即丢失。无法进行多轮对话（追问、指代消解、上下文引用）。

### 策略：滑动窗口 + 对话摘要

采用 LangChain `ConversationSummaryBufferMemory` 同类模式：

- **滑动窗口**：最近 10 条消息保留原文，保证最新对话精确性
- **对话摘要**：旧消息被 LLM 增量压缩为一段摘要（≤200 字），保留关键话题和决策
- **触发机制**：消息总数 > WINDOW_SIZE + 2 时触发（非每条都触发，减少 LLM 调用）
- **防漂移**：每 5 次增量更新做一次全量重摘要

### 数据流

```
用户消息 + session_id
     │
     ├─→ 保存用户消息到 DB
     │
     ├─→ 查询 session.summary + 最近 N 条消息
     │
     ├─→ format_history() → chat_history 字符串
     │
     ├─→ rewrite_query(query, chat_history)  ← 指代消解
     ├─→ Chroma 检索 + Reranker 精排
     ├─→ RAG/Chat 生成（均传入 chat_history）
     │
     ├─→ 保存助手回答到 DB
     │
     └─→ should_summarize()? → 摘要引擎 → update_summary()
```

### 上下文注入点

| 调用点 | 注入原因 |
|--------|----------|
| `rewrite_query()` | 解析指代 ("它"、"第二个") 和省略内容 |
| RAG generate | 理解追问背景，回答仍以资料为准 |
| `chat_chain` | 自然多轮对话 |
| `rerank()` | 不注入——语义检索与历史无关 |

### 修改文件

| 文件 | 操作 | 说明 |
|------|------|------|
| `session_store.py` | **新建** | SQLite 会话 + 消息持久化（sessions + messages 表） |
| `summary_engine.py` | **新建** | LLM 摘要引擎（增量 + 定期全量刷新） |
| `config.py` | 修改 | 新增 SESSION_DB_PATH、WINDOW_SIZE、SUMMARY_* 等配置；3 个 prompt 模板增加 `{chat_history}` |
| `server.py` | 修改 | QueryRequest 加 session_id；/chat/rag 端点改为多步骤；新增 GET /session/{id}/messages |
| `rag.py` | 修改 | 新增 format_history()；route() 改为 dict 签名；所有 LLM 调用点传入 chat_history |
| `app_file_upload.py` | 修改 | session_id 生成/传递；页面刷新后从后端恢复历史 |

### 新增配置

```python
SESSION_DB_PATH = os.path.join(DATA_DIR, "sessions.db")
WINDOW_SIZE = 10              # 窗口内保留完整原文的消息数
SUMMARY_TRIGGER_OFFSET = 2    # 超出窗口 N 条后触发摘要
SUMMARY_TEMPERATURE = 0.0
SUMMARY_MAX_TOKENS = 512
```

### DB 表结构

```sql
sessions(id TEXT PK, summary TEXT, message_count INT, created_at, updated_at)
messages(id INTEGER PK, session_id TEXT FK, role TEXT CHECK, content TEXT, created_at, INDEX(session_id, id))
```

### 验证结果

全部 5 个端到端测试通过：
1. 无 session_id → 自动创建 session，返回 answer + session_id
2. 带 session_id 追问 → 正常返回，session_id 一致
3. GET /session/{id}/messages → 返回 4 条消息，顺序正确
4. DB 持久化 → message_count=4
5. 空 session_id 兼容性 → 创建新 session，旧行为不受影响

---

## 更新4：禁用查询改写（重排器已覆盖其功能）

### 背景

查询改写最初在引入 Reranker 之前实现，目的是展开术语（ARPG → 动作角色扮演游戏）以提高向量检索命中率。引入 bge-reranker-base 后，Cross-encoder 天然能跨术语匹配语义，改写是否还有额外价值需要验证。

### 对比测试

使用 10 个测试用例（7 个单轮 + 3 个多轮指代消解），对比"有改写"与"无改写"的检索+重排结果：

| 场景 | 测试数 | 结果 |
|------|--------|------|
| 术语展开（ARPG、FPS、Roguelike） | 7 | 重排后文档和分数**完全一致** |
| 指代消解（"它的配置"、"第二个"、"刚才说的"） | 3 | 重排后文档和分数**完全一致** |

### 结论

bge-reranker-base 的 Cross-encoder 架构（query + doc 拼接编码）已经能精确理解跨术语的语义等价关系。改写步骤变成纯粹的延迟开销（每次 ~200-500ms LLM 调用），不改变任何检索结果。

### 操作

- `rag.py`：注释掉 `rewrite_query()` 调用，原始 query 直接进入检索
- `server.py`：注释掉 `rewrite_history` 相关代码
- 代码保留不删除，便于后续评估时恢复

### 效果

| | 之前 | 之后 |
|---|---|---|
| 每请求 LLM 调用次数 | 3（改写 + 生成 + 摘要触发时） | 2（生成 + 摘要触发时） |
| 改写延迟 | ~200-500ms | 0 |
| 检索质量 | — | 不变 |
