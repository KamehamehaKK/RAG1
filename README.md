# RAG 知识库助手

基于 RAG（检索增强生成）技术的智能知识库问答系统。上传文档后，AI 能够基于文档内容回答问题，支持多轮对话、历史管理、文档管理等功能。

## 功能特性

- **RAG 问答**：支持 txt / pdf / md / docx / csv 等多种格式文档的知识库问答
- **精排优化**：粗筛 + Cross-Encoder 重排序，提升检索精度
- **多轮对话**：滑动窗口 + 增量摘要管理长对话上下文
- **会话管理**：对话历史持久化，支持新建/切换/删除会话
- **文档管理**：支持上传/查看/删除文档，删除时自动清理向量库
- **Web 界面**：Streamlit 前端，侧边栏对话历史 + 底部用户菜单

## 技术栈

| 组件 | 技术 |
|------|------|
| LLM | DeepSeek API |
| Embedding | SentenceTransformers (paraphrase-multilingual-MiniLM-L12-v2) |
| 向量库 | ChromaDB |
| Reranker | BAAI/bge-reranker-base (Cross-Encoder) |
| 后端 | FastAPI + Uvicorn |
| 前端 | Streamlit |
| 文本分割 | LangChain RecursiveCharacterTextSplitter |

## 环境要求

- Python 3.10+
- 可用的 DeepSeek API Key（或其他兼容 OpenAI 接口的 LLM）

## 快速开始

### 1. 克隆项目

```bash
git clone https://github.com/你的用户名/你的仓库名.git
cd 你的仓库名
```

### 2. 创建虚拟环境（推荐）

```bash
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 3. 安装依赖

```bash
pip install -r requirements.txt
```

### 4. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入你的 API Key：

```
LLM_API_KEY=sk-your-api-key-here
LLM_BASE_URL=https://api.deepseek.com
```

### 5. 启动后端服务

```bash
python server.py
```

FastAPI 后端运行在 `http://127.0.0.1:8001`

### 6. 启动前端界面

打开另一个终端窗口，运行：

```bash
streamlit run app_file_upload.py
```

Streamlit 前端运行在 `http://localhost:8501`

## 使用方式

1. 在浏览器中打开 `http://localhost:8501`
2. 点击侧边栏「新对话」开始
3. 通过侧边栏底部「用户」→「知识库管理」上传文档（txt / pdf / md / docx / csv）
4. 点击「重建知识库索引」将文档写入向量库
5. 在对话框中提问，AI 将基于知识库内容回答

## 项目结构

```
├── server.py              # FastAPI 后端入口
├── app_file_upload.py     # Streamlit 前端界面
├── config.py              # 应用配置（提示词、模型、阈值等）
├── rag.py                 # RAG 检索 + 生成链
├── knowledge_base.py      # 文档入库、MD5 去重、向量存储
├── vector_stores.py       # 向量检索封装
├── session_store.py       # 会话与消息持久化 (SQLite)
├── summary_engine.py      # 对话摘要引擎
├── test_api.py            # API 测试
├── requirements.txt       # Python 依赖
├── .env.example           # 环境变量模板
├── .gitignore             # Git 忽略规则
└── markdown/              # 项目文档目录
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/chat/rag` | RAG 对话 |
| POST | `/index/rebuild` | 重建知识库索引 |
| GET | `/sessions` | 获取会话列表 |
| GET | `/session/{id}/messages` | 获取会话消息 |
| DELETE | `/session/{id}` | 删除会话 |
| DELETE | `/files/{filename}` | 删除文档（含向量） |

## 配置说明

主要配置项在 `config.py` 中，可根据需要调整：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `LLM_MODEL` | `deepseek-v4-pro` | LLM 模型名称 |
| `CHUNK_SIZE` | `500` | 文本分割块大小 |
| `CHUNK_OVERLAP` | `50` | 文本分割重叠 |
| `RETRIEVAL_K` | `10` | 粗筛检索返回数量 |
| `RERANKER_TOP_K` | `3` | Reranker 精筛保留数量 |
| `RERANKER_THRESHOLD` | `0.3` | 相关性阈值，低于此值走聊天模式 |
| `WINDOW_SIZE` | `10` | 对话上下文保留轮数 |

## 运行测试

```bash
pytest test_api.py -v
```

## 注意事项

- 首次运行时会自动下载 Embedding 和 Reranker 模型，需要一定的网络带宽
- `data/` 目录存放 SQLite 数据库和上传文件，`chroma_db/` 存放向量数据，这些均不纳入版本控制
- 如需更换 LLM 提供商，修改 `.env` 中的 `LLM_BASE_URL` 和 `LLM_API_KEY` 即可（需兼容 OpenAI API 格式）
