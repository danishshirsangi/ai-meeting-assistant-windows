import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.providers import ChatClient, PROVIDERS, _read_stream
from core.resume_rag import ResumeRAG


@pytest.mark.parametrize("provider", sorted(set(PROVIDERS) - {"GEMINI"}))
def test_text_arrives_before_stream_ends(provider, monkeypatch):
    client = ChatClient(provider, "fake", "model")
    received = []

    def lines(chunk_size):
        yield b": heartbeat"
        yield b'data: {"choices":[{"delta":{"reasoning_content":"hidden"}}]}'
        assert not received
        for token in ("First", " word"):
            event = ({"type": "content_block_delta", "delta": {"type": "text_delta", "text": token}}
                     if client.claude else {"choices": [{"delta": {"content": token}}]})
            yield b"data: " + json.dumps(event).encode()
            assert received[-1] == token
        yield b'data: {"type":"message_stop"}' if client.claude else b"data: [DONE]"

    response = SimpleNamespace(status_code=200, headers={}, iter_lines=lines, close=Mock())
    request = Mock(return_value=response)
    monkeypatch.setattr(client._session, "request", request)
    messages = [{"role": "system", "content": "test"}, {"role": "user", "content": "question"}]
    assert client.chat(messages, on_chunk=received.append) == "First word"
    assert request.call_args.kwargs["json"]["stream"]
    assert received == ["First", " word"]
    response.close.assert_called_once()


def test_stream_disconnect_preserves_first_text():
    received = []
    response = SimpleNamespace(headers={}, iter_lines=lambda **kw: [b'data: {"choices":[{"delta":{"content":"Hi"}}]}'])
    with pytest.raises(RuntimeError, match="closed early"):
        _read_stream(response, received.append)
    assert received == ["Hi"]


def test_nonstreaming_server(monkeypatch):
    client = ChatClient("OPENAI", "fake", "model")
    response = Mock(status_code=200, headers={"Content-Type": "application/json"})
    response.json.return_value = {"choices": [{"message": {"content": "Hi"}}]}
    monkeypatch.setattr(client._session, "request", Mock(return_value=response))
    received = []
    assert client.chat([], on_chunk=received.append) == "Hi"
    assert received == ["Hi"]


def test_short_resume_avoids_network(tmp_path):
    client = Mock()
    rag = ResumeRAG(client, tmp_path)
    with rag._connect() as db:
        db.executemany("INSERT INTO chunks(source_type,filename,chunk_text,embedding) VALUES ('resume','cv',?,'[1]')",
                       [(str(i),) for i in range(4)])
    assert rag.retrieve("question") == ["0", "1", "2", "3"]
    client.embed.assert_not_called()
    client.embed.return_value = [[1]]
    assert len(rag.retrieve("question", 2)) == 2
    client.embed.assert_called_once()
