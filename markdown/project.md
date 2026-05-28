# Step 1 - 环境搭建 & 前端初始化

## 创建项目结构
```bash
mkdir data
```

## 安装依赖
```bash
pip install streamlit requests python-docx
```

## 前端页面 `app_file_upload.py`

基于 Streamlit 的 RAG 聊天机器人前端，包含：

| 功能 | 说明 |
|------|------|
| 文件上传 | 侧边栏上传 txt/pdf/md/docx/csv 至 `data/` 目录 |
| 文档管理 | 列表展示文件名、大小，支持 docx 文本预览（弹窗） |
| 文件删除 | 弹窗确认后删除 |
| 知识库索引 | 调用 `POST /index/rebuild` 重建后端索引 |
| 聊天对话 | 调用 `POST /chat/rag` 进行 RAG 问答 |

## 前端骨架布局

```
┌──────────────────────────────────────────────────┐
│  st.set_page_config(page_title="RAG 知识库助手")  │
├────────────────┬─────────────────────────────────┤
│  侧边栏 (300px) │  主区域                          │
│                │                                 │
│  📁 文档管理    │  🤖 RAG 知识库助手                │
│  ┌───────────┐ │                                 │
│  │ file_     │ │  ┌─────────────────────────┐    │
│  │ uploader  │ │  │  用户消息 (chat_message)  │    │
│  └───────────┘ │  │  AI 回答 (chat_message)   │    │
│                │  │  ...多轮对话...            │    │
│  ───────────── │  └─────────────────────────┘    │
│  📄 已上传文档  │                                 │
│  ┌───────────┐ │  ┌─────────────────────────┐    │
│  │📎 a.txt   │ │  │  chat_input             │    │
│  │  (1.2KB)  │ │  │  "请输入你的问题..."     │    │
│  │  [📖][🗑] │ │  └─────────────────────────┘    │
│  │📎 b.docx  │ │                                 │
│  │  (45KB)   │ │                                 │
│  │  [📖][🗑] │ │                                 │
│  └───────────┘ │                                 │
│                │                                 │
│  ───────────── │                                 │
│  [🔄 重建索引] │                                 │
└────────────────┴─────────────────────────────────┘
│                    📖 弹窗 / 🗑 弹窗 (居中)        │
└──────────────────────────────────────────────────┘
```

### 弹窗 (Dialog)

| 触发 | 弹窗 | 说明 |
|------|------|------|
| 📖 按钮 | `show_content_dialog` | `width="large"`，展示文件完整内容/编码预览 |
| 🗑 按钮 | `confirm_delete_dialog` | 居中确认框，确认后删除，取消则关闭 |

启动命令：
```bash
streamlit run app_file_upload.py
```

---

# Step 2 — 知识库判重 & 向量存储

## 依赖安装

```bash
pip install chromadb langchain langchain-chroma langchain-text-splitters sentence-transformers
```

或最小化依赖：
```bash
pip install chromadb langchain-text-splitters
```

## 文件变更

| 文件 | 操作 |
|------|------|
| `knowledge_base.py` | 实现 MD5 判重 + KnowledgeBaseService 类 |
| `data/md5_records.db` | SQLite 数据库（运行时自动创建） |
| `requirements.txt` | 新建 — 项目依赖清单 |

## MD5 判重模块

### SQLite 表结构

数据库文件: `data/md5_records.db`

```sql
CREATE TABLE IF NOT EXISTS md5_records (
    hash TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_created_at ON md5_records(created_at);
```

### 模块级函数

| 函数 | 签名 | 功能 |
|------|------|------|
| `getInto_md5` | `(text: str) -> str` | 计算文本的 MD5 哈希值（utf-8 编码） |
| `check_md5` | `(md5_hash: str) -> bool` | 查询 SQLite，判断 hash 是否已存在 |
| `save_md5` | `(md5_hash: str, source: str) -> None` | 将 hash + source 写入 md5_records 表 |

依赖：`hashlib`（标准库）、`sqlite3`（标准库），无需额外安装。

## KnowledgeBaseService 类

```python
class KnowledgeBaseService:
    def __init__(self, persist_dir: str = "./chroma_db"):
        # 初始化 Chroma 客户端，配置持久化目录
        # 初始化 RecursiveCharacterTextSplitter（chunk_size=500, chunk_overlap=50）
        # 获取或创建 Chroma collection "knowledge_base"

    def upload_str(self, text: str, source: str = "manual") -> dict:
        # 1. 计算 MD5: getInto_md5(text)
        # 2. 判重: check_md5(hash) → 如重复则 return {"status": "skipped", "hash": ...}
        # 3. 文本分割: splitter.split_text(text) → List[str]
        # 4. 向量存储: chroma.add_texts(chunks, metadatas=[{"source": source, "hash": hash}, ...])
        # 5. 保存 MD5: save_md5(hash, source)
        # 6. 返回: {"status": "ok", "hash": ..., "chunks": N}
```

### 文本分割策略

使用 **RecursiveCharacterTextSplitter**（langchain 内置，一行实例化）：
- 参数：`chunk_size=500, chunk_overlap=50`
- 分割优先级：`\n\n` → `\n` → ` ` → 字符
- 尽量保持段落/句子完整，是 RAG 项目的事实标准

## 数据流

```
文本输入 → getInto_md5() → check_md5() 
                              ↓ 重复 → 跳过，返回 {"status": "skipped"}
                              ↓ 不重复
                         splitter.split_text() → chroma.add_texts() → save_md5()
                                                      ↓
                                              返回 {"status": "ok", ...}
```

## 验证方式

```python
# 1. 测试 MD5 判重
from knowledge_base import getInto_md5, check_md5, save_md5
h = getInto_md5("hello world")
assert check_md5(h) == False
save_md5(h, "test")
assert check_md5(h) == True

# 2. 测试向量存储 + 判重集成
from knowledge_base import KnowledgeBaseService
kb = KnowledgeBaseService()
r1 = kb.upload_str("你好世界，这是一个测试。")
# r1 = {"status": "ok", "hash": "...", "chunks": 1}
r2 = kb.upload_str("你好世界，这是一个测试。")
# r2 = {"status": "skipped", "hash": "..."}
```

---

# Step 3 — 向量检索器

## 概述

创建检索器模块，负责将用户问题向量化并在 Chroma 向量库中做相似度搜索，返回相关文档片段。这是 RAG 流程中"查询 → 检索"的关键桥梁。

## 文件变更

| 文件 | 操作 |
|------|------|
| `vector_stores.py` | 新建 — VectorStoreRetriever 检索器类 |
| `knowledge_base.py` | 修改 — 显式声明 embedding_function，供检索器共用 |

## VectorStoreRetriever 类

```python
class VectorStoreRetriever:
    def __init__(self, collection, embedding_function):
        # 接收 Chroma collection + embedding function
        # 确保查询时与入库使用同一模型

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        # 1. query → embedding_function → 向量
        # 2. collection.query(query_embeddings=...)
        # 3. 返回 [{content, metadata, distance}, ...]
```

## 关键设计

- **Embedding 一致性**: 检索时必须使用与入库相同的 embedding 模型（all-MiniLM-L6-v2），否则向量空间不匹配，检索结果无意义
- **只做检索**: 单一职责，返回原始检索结果，不做任何文本生成
- **参数化 top_k**: 默认 3，可调

## 数据流

```
用户问题 → VectorStoreRetriever.retrieve(query)
              ↓
         embedding_function(query) → 向量
              ↓
         collection.query(向量, top_k)
              ↓
         [{content, metadata, distance}, ...]
```

## 验证方式

```python
from knowledge_base import KnowledgeBaseService
from vector_stores import VectorStoreRetriever

kb = KnowledgeBaseService()
retriever = VectorStoreRetriever(kb.collection, kb.ef)

# 确保知识库中有数据后执行
results = retriever.retrieve("什么是RAG？", top_k=3)
for r in results:
    print(r["content"][:100], r["distance"])
```

---

# Step 4 — RAG Chain（提示词增强 + LLM 生成）

## 概述

创建 `rag.py`，将检索器、提示词模板、大模型串联成完整的 RAG chain，实现"用户提问 → 检索 → 提示词增强 → LLM 生成"的端到端流程。

## 文件变更

| 文件 | 操作 |
|------|------|
| `rag.py` | 新建 — RAG chain 模块 |
| `config.py` | 修改 — 更新提示词模板为严谨版 |
| `requirements.txt` | 修改 — 新增 langchain-core, langchain-openai |

## rag.py 结构

```python
def format_docs(docs: list[dict]) -> str:
    # 将检索结果拼接为上下文字符串
    # 格式: [来源 N] (文件: xxx)\n内容

def get_chain(retriever: VectorStoreRetriever):
    # 构建 LangChain RunnableSequence:
    #   检索 → 格式化 → ChatPromptTemplate → LLM → StrOutputParser
    # LLM: ChatOpenAI → DeepSeek (OpenAI 兼容 API)
    # 使用 config.py 中的 RAG_PROMPT_TEMPLATE
```

## 提示词模板

```
你是一个严谨的知识库助手。请严格遵守以下规则：
1. 仅根据下方"相关资料"中的内容回答问题
2. 逐段分析资料内容，找出与用户问题相关的信息
4. 如果资料中仅部分相关，只回答相关的部分，并说明哪些问题资料未覆盖
5. 如果资料中完全找不到相关信息，直接回答："资料不足，无法回答该问题。"
6. 禁止使用你自己的知识或猜测来补充回答
7. 禁止编造资料中不存在的数据、事实或结论
```

## 数据流

```
用户问题 (str)
    │
    ▼
retriever.retrieve(query)         # 问题向量化 → 相似度搜索
    │
    ▼
format_docs(docs)                 # [{content, metadata}] → 上下文字符串
    │
    ▼
prompt.format(context, question)  # 填入 RAG_PROMPT_TEMPLATE
    │
    ▼
llm.invoke(prompt)                # DeepSeek 生成回答
    │
    ▼
StrOutputParser()                 # 提取纯文本
```

## 关键设计

- **DeepSeek 走 OpenAI 兼容通道**：`ChatOpenAI(base_url="https://api.deepseek.com")`，无需额外 SDK
- **API Key 走环境变量**：`DEEPSEEK_API_KEY`，不硬编码
- **rag.py 独立可用**：不修改 server.py 和 app_file_upload.py，后续 Step 再集成
- **防幻觉**：提示词模板强制要求仅基于资料回答，禁止编造

## 验证方式

```python
from knowledge_base import KnowledgeBaseService
from vector_stores import VectorStoreRetriever
from rag import get_chain

kb = KnowledgeBaseService()
retriever = VectorStoreRetriever(kb.collection, kb.ef)
chain = get_chain(retriever)

# 单次问答
answer = chain.invoke("什么是RAG？")
print(answer)
```

## 后续预留

- Step 5: server.py `/chat/rag` 接口集成 + app_file_upload.py 前端对接
- Step 6: 流式输出（`chain.astream()` → `st.write_stream()`）
