"""Conversation summarization engine for Sliding Window + Summary strategy.

Incremental summary: feed new messages into existing summary.
Periodic full refresh: re-summarize from scratch every FULL_REFRESH_INTERVAL
incremental updates to prevent summary drift.
"""

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

import config
from session_store import get_session

FULL_REFRESH_INTERVAL = 5

_incremental_count: dict[str, int] = {}


INCREMENTAL_SUMMARY_PROMPT = """你是一个对话摘要助手。你的任务是将新对话内容合并到现有摘要中。

规则：
1. 保留用户提出的所有关键话题和问题
2. 保留助手给出的重要结论、推荐或决策
3. 保留用户表达过的偏好和需求
4. 忽略闲聊、寒暄和重复内容
5. 使用简洁的中文，长度控制在200字以内
6. 如果现有摘要已经涵盖了新对话的内容，只需在摘要中做最小更新

现有摘要：
{existing_summary}

新的对话内容：
{new_messages}

请输出更新后的摘要（直接输出摘要文本，不要加前缀）："""


FULL_SUMMARY_PROMPT = """你是一个对话摘要助手。请将以下对话历史压缩为一个简洁的摘要，保留对未来对话有用的关键信息。

规则：
1. 保留用户提出的所有关键话题和问题
2. 保留助手给出的重要结论、推荐或决策
3. 保留用户表达过的偏好和需求
4. 忽略闲聊、寒暄和重复内容
5. 使用简洁的中文，长度控制在200字以内

对话内容：
{messages}

请输出摘要（直接输出摘要文本，不要加前缀）："""


def should_summarize(session_id: str) -> bool:
    session = get_session(session_id)
    if not session:
        return False
    return session["message_count"] > config.WINDOW_SIZE + config.SUMMARY_TRIGGER_OFFSET


def _create_summary_llm():
    from rag import _create_llm
    return _create_llm(
        temperature=config.SUMMARY_TEMPERATURE,
        max_tokens=config.SUMMARY_MAX_TOKENS,
    )


def _format_messages_for_summary(messages: list[dict]) -> str:
    lines = []
    for msg in messages:
        role_label = "用户" if msg["role"] == "user" else "助手"
        content = msg["content"]
        if len(content) > 500:
            content = content[:500] + "..."
        lines.append(f"{role_label}: {content}")
    return "\n".join(lines)


def generate_incremental_summary(existing_summary: str, new_messages: list[dict]) -> str:
    llm = _create_summary_llm()
    prompt = ChatPromptTemplate.from_template(INCREMENTAL_SUMMARY_PROMPT)
    chain = prompt | llm | StrOutputParser()
    new_text = _format_messages_for_summary(new_messages)
    result = chain.invoke({
        "existing_summary": existing_summary or "(无现有摘要，这是第一次摘要)",
        "new_messages": new_text,
    })
    return result.strip()


def generate_full_summary(messages: list[dict]) -> str:
    llm = _create_summary_llm()
    prompt = ChatPromptTemplate.from_template(FULL_SUMMARY_PROMPT)
    chain = prompt | llm | StrOutputParser()
    text = _format_messages_for_summary(messages)
    result = chain.invoke({"messages": text})
    return result.strip()


def summarize_session(session_id: str, messages_to_summarize: list[dict]) -> str:
    session = get_session(session_id)
    existing_summary = session["summary"] if session else ""

    count = _incremental_count.get(session_id, 0)

    if count >= FULL_REFRESH_INTERVAL:
        new_summary = generate_full_summary(messages_to_summarize)
        _incremental_count[session_id] = 0
    else:
        new_summary = generate_incremental_summary(existing_summary, messages_to_summarize)
        _incremental_count[session_id] = count + 1

    return new_summary
