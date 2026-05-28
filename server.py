from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import config
from knowledge_base import KnowledgeBaseService
from vector_stores import VectorStoreRetriever
from rag import get_chain, format_history
from session_store import (
    create_session, add_message, get_session,
    get_recent_window, get_all_messages, get_unsummarized_messages,
    update_summary, list_sessions, delete_session,
)
from summary_engine import should_summarize, summarize_session

app = FastAPI(title=config.API_TITLE)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

kb = KnowledgeBaseService()
retriever = VectorStoreRetriever(kb.collection, kb.ef)
chain = get_chain(retriever)


class QueryRequest(BaseModel):
    query: str
    session_id: str | None = None


@app.post("/index/rebuild")
def rebuild_index():
    result = kb.rebuild_from_files()
    return result


@app.post("/chat/rag")
def chat_rag(req: QueryRequest):
    sid = req.session_id or create_session()
    add_message(sid, "user", req.query)

    session = get_session(sid)
    recent_msgs = get_recent_window(sid, config.WINDOW_SIZE)
    chat_history = format_history(
        session.get("summary", ""),
        recent_msgs,
        exclude_last=1,
    )
    # 查询改写已禁用，rewrite_history 不再需要（保留代码供后续评估）
    # light_msgs = recent_msgs[-config.REWRITE_WINDOW * 2:]
    # rewrite_history = format_history("", light_msgs, exclude_last=1)

    print(f"[DEBUG] session_id={sid[:8]}... msgs={session['message_count']} "
          f"hist={len(chat_history)} q={req.query[:30]}")

    answer = chain.invoke({
        "query": req.query,
        "chat_history": chat_history,
    })

    add_message(sid, "assistant", answer)

    if should_summarize(sid):
        msgs = get_unsummarized_messages(sid, config.WINDOW_SIZE)
        if msgs:
            new_summary = summarize_session(sid, msgs)
            update_summary(sid, new_summary)

    return {"answer": answer, "session_id": sid}


@app.get("/session/{session_id}/messages")
def get_session_messages(session_id: str):
    return {"messages": get_all_messages(session_id)}


@app.get("/sessions")
def get_sessions():
    return {"sessions": list_sessions()}


@app.delete("/session/{session_id}")
def remove_session(session_id: str):
    delete_session(session_id)
    return {"ok": True}


@app.delete("/files/{filename}")
def remove_file(filename: str):
    import os

    filepath = os.path.join(config.DATA_DIR, filename)
    if not os.path.isfile(filepath):
        return {"status": "error", "message": "文件不存在"}
    result = kb.delete_by_source(filename)
    os.remove(filepath)
    return {"status": "ok", **result}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
