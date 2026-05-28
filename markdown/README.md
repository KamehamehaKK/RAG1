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

## 项目结构

```
cc-rag2/
├── server.py              # FastAPI 后端入口
├── app_file_upload.py     # Streamlit 前端
├── config.py              # 应用配置
├── rag.py                 # RAG 检索 + 生成链
├── knowledge_base.py      # 文档入库、MD5 去重、向量存储
├── vector_stores.py       # 向量检索封装
├── session_store.py       # 会话与消息持久化 (SQLite)
├── summary_engine.py      # 对话摘要引擎
├── .env.example           # 环境变量模板
├── .env                   # 环境变量（不提交）
└── requirements.txt       # Python 依赖
```

## 快速开始

### 1. 环境准备

```bash
pip install -r requirements.txt
```

### 2. 配置 API Key

```bash
cp .env.example .env
# 编辑 .env，填入你的 DeepSeek API Key
```

### 3. 启动后端

```bash
python server.py
# FastAPI 运行在 http://127.0.0.1:8001
```

### 4. 启动前端

```bash
streamlit run app_file_upload.py
# Streamlit 运行在 http://localhost:8501
```

### 5. 使用

1. 点击左侧「新对话」开始
2. 通过左侧底部「用户」→「知识库管理」上传文档
3. 点击「重建知识库索引」同步文档到向量库
4. 在对话框中提问，AI 将基于知识库内容回答

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/chat/rag` | RAG 对话 |
| POST | `/index/rebuild` | 重建知识库索引 |
| GET | `/sessions` | 获取会话列表 |
| GET | `/session/{id}/messages` | 获取会话消息 |
| DELETE | `/session/{id}` | 删除会话 |
| DELETE | `/files/{filename}` | 删除文档（含向量） |

## 运行测试

```bash
pytest test_api.py -v
```
