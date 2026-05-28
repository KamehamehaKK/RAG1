from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI

import config


def format_docs(docs: list[dict]) -> str:
    parts = []
    for i, doc in enumerate(docs, 1):
        src = doc["metadata"].get("source", "unknown")
        parts.append(f"[来源 {i}] (文件: {src})\n{doc['content']}")
    return "\n\n---\n\n".join(parts)


def format_history(summary: str, recent_messages: list[dict], exclude_last: int = 0) -> str:
    """Combine running summary + recent full-text messages into one context string."""
    parts = []
    msgs = recent_messages[:-exclude_last] if exclude_last > 0 else recent_messages

    if summary and summary.strip():
        parts.append(f"## 对话历史摘要\n{summary.strip()}")

    if msgs:
        lines = ["## 近期对话"]
        for msg in msgs:
            role_label = "用户" if msg["role"] == "user" else "助手"
            lines.append(f"{role_label}: {msg['content']}")
        parts.append("\n".join(lines))

    return "\n\n".join(parts) if parts else ""


def _create_llm(temperature=None, max_tokens=None):
    return ChatOpenAI(
        model=config.LLM_MODEL,
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        temperature=temperature if temperature is not None else config.LLM_TEMPERATURE,
        max_tokens=max_tokens if max_tokens is not None else config.LLM_MAX_TOKENS,
    )


def rewrite_query(query: str, chat_history: str = "") -> str:
    prompt = ChatPromptTemplate.from_template(config.QUERY_REWRITE_PROMPT)
    llm = _create_llm(temperature=0.0, max_tokens=200)
    chain = prompt | llm | StrOutputParser()
    return chain.invoke({"query": query, "chat_history": chat_history}).strip()


# ============================================================
# Reranker
# ============================================================
_reranker = None


def _init_reranker():
    global _reranker
    if _reranker is None:
        from sentence_transformers import CrossEncoder
        _reranker = CrossEncoder(config.RERANKER_MODEL)
    return _reranker


def rerank(query: str, docs: list[dict]) -> list[tuple[dict, float]]:
    """用 Cross-encoder 对候选文档打分排序，返回 [(doc, score), ...] 按分数降序"""
    reranker = _init_reranker()
    pairs = [[query, doc["content"]] for doc in docs]
    scores = reranker.predict(pairs)
    if isinstance(scores, float):
        scores = [scores]
    scored = list(zip(docs, scores))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored


# ============================================================
# Chains
# ============================================================
def get_chat_chain():
    prompt = ChatPromptTemplate.from_template(config.CHAT_PROMPT)
    llm = _create_llm()
    chain = prompt | llm | StrOutputParser()
    return chain


def get_rag_chain(retriever):
    llm = _create_llm()
    chat_chain = get_chat_chain()
    rag_prompt = ChatPromptTemplate.from_template(config.RAG_PROMPT_TEMPLATE)

    def route(inputs: dict) -> str:
        query = inputs["query"]
        chat_history = inputs.get("chat_history", "")

        # 1. 查询改写 —— 经实测，bge-reranker-base 已能跨术语匹配，改写无额外收益，暂时禁用
        # rewrite_history = inputs.get("rewrite_history", chat_history)
        # rewritten = rewrite_query(query, rewrite_history)
        # docs = retriever.retrieve(rewritten, top_k=config.RETRIEVAL_K)
        docs = retriever.retrieve(query, top_k=config.RETRIEVAL_K)

        if not docs:
            return chat_chain.invoke({"question": query, "chat_history": chat_history})

        # 3. Reranker 精排（用原始 query 判断相关性）
        scored = rerank(query, docs)

        # 4. 分数判断：低于阈值 → 聊天模式
        if scored[0][1] < config.RERANKER_THRESHOLD:
            return chat_chain.invoke({"question": query, "chat_history": chat_history})

        # 5. RAG：取精排后的 top 文档，生成回答
        top_docs = [d for d, _ in scored[:config.RERANKER_TOP_K]]
        context = format_docs(top_docs)
        chain = rag_prompt | llm | StrOutputParser()
        return chain.invoke({"context": context, "question": query, "chat_history": chat_history})

    return RunnableLambda(route)


# Backward-compatible alias
get_chain = get_rag_chain
