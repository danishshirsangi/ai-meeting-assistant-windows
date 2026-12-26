from unittest.mock import Mock
from core.resume_rag import ResumeRAG


def test_resume_upload_falls_back_when_embeddings_fail(tmp_path):
    client = Mock()
    client.embed.side_effect = RuntimeError("offline")
    rag = ResumeRAG(client, tmp_path / "index")
    path = tmp_path / "resume.txt"
    path.write_text("Python and BigQuery", encoding="utf-8")
    assert rag.add_file(path) == 1
    assert rag.last_index_mode == "keyword"
    assert rag.resume_name() == "resume.txt"
    assert rag.retrieve("BigQuery") == ["Python and BigQuery"]


def test_query_failure_falls_back_to_keyword(tmp_path):
    client = Mock()
    client.embed.side_effect = RuntimeError("quota")
    rag = ResumeRAG(client, tmp_path)
    with rag._connect() as db:
        db.executemany("INSERT INTO chunks(source_type, filename, chunk_text, embedding) VALUES ('resume', 'cv', ?, '[1, 2]')",
                       [("Python",), ("BigQuery pipeline",), ("Excel",), ("Accounting",), ("Spark",)])
    assert rag.retrieve("BigQuery", 1) == ["BigQuery pipeline"]
    client.embed.assert_called_once()


def test_invalid_vector_dimension_falls_back(tmp_path):
    client = Mock()
    client.embed.return_value = [[1, 2, 3]]
    rag = ResumeRAG(client, tmp_path)
    with rag._connect() as db:
        db.executemany("INSERT INTO chunks(source_type, filename, chunk_text, embedding) VALUES ('resume', 'cv', ?, '[1, 2]')",
                       [("Python",), ("BigQuery",)])
    assert rag.retrieve("BigQuery", 1) == ["BigQuery"]
