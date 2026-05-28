import pytest
import httpx
import os
import sys

BASE_URL = "http://127.0.0.1:8001"


def _server_ready():
    try:
        resp = httpx.get(f"{BASE_URL}/sessions", timeout=2)
        return resp.status_code == 200
    except Exception:
        return False


requires_server = pytest.mark.skipif(
    not _server_ready(),
    reason="后端未启动 (python server.py)",
)


class TestSessionEndpoints:
    """会话相关接口测试"""

    @requires_server
    def test_list_sessions(self):
        resp = httpx.get(f"{BASE_URL}/sessions")
        assert resp.status_code == 200
        data = resp.json()
        assert "sessions" in data
        assert isinstance(data["sessions"], list)

    @requires_server
    def test_chat_creates_session(self):
        resp = httpx.post(
            f"{BASE_URL}/chat/rag",
            json={"query": "你好，这是一个测试"},
            timeout=30,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert "session_id" in data
        assert len(data["session_id"]) > 0

    @requires_server
    def test_get_session_messages(self):
        # 先发一条消息创建会话
        chat_resp = httpx.post(
            f"{BASE_URL}/chat/rag",
            json={"query": "测试消息内容"},
            timeout=30,
        )
        sid = chat_resp.json()["session_id"]

        # 获取该会话的消息
        resp = httpx.get(f"{BASE_URL}/session/{sid}/messages")
        assert resp.status_code == 200
        data = resp.json()
        assert "messages" in data
        msgs = data["messages"]
        assert len(msgs) >= 2  # 至少有 user + assistant
        assert msgs[0]["role"] == "user"
        assert msgs[1]["role"] == "assistant"

    @requires_server
    def test_delete_session(self):
        # 创建并删除会话
        chat_resp = httpx.post(
            f"{BASE_URL}/chat/rag",
            json={"query": "将被删除的测试"},
            timeout=30,
        )
        sid = chat_resp.json()["session_id"]

        resp = httpx.delete(f"{BASE_URL}/session/{sid}")
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

        # 确认已删除
        resp2 = httpx.get(f"{BASE_URL}/session/{sid}/messages")
        assert resp2.status_code == 200
        assert resp2.json()["messages"] == []


class TestIndexEndpoints:
    """索引相关接口测试"""

    @requires_server
    def test_rebuild_index(self):
        resp = httpx.post(f"{BASE_URL}/index/rebuild", timeout=60)
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "files" in data
        assert "indexed" in data


class TestFileEndpoints:
    """文件管理接口测试"""

    @requires_server
    def test_delete_nonexistent_file(self):
        resp = httpx.delete(f"{BASE_URL}/files/nonexistent_file_xyz.txt")
        data = resp.json()
        assert data["status"] == "error"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
