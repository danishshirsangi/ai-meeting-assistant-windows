from pathlib import Path
import zipfile

def load_document(path):
    path = Path(path)
    if path.stat().st_size > 12 * 1024 * 1024:
        raise ValueError("Choose a resume smaller than 12 MB.")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("Unlock the PDF before uploading it.")
            if len(doc) > 100:
                raise ValueError("Please upload at most 100 pages.")
            return "\n".join(page.get_text("text") for page in doc)
    if suffix == ".docx":
        from docx import Document
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 50_000_000:
                raise ValueError("The expanded document is too large.")
        doc = Document(path)
        lines = [p.text for p in doc.paragraphs if p.text.strip()]
        lines.extend(c.text for t in doc.tables for row in t.rows for c in row.cells)
        return "\n".join(lines)
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8-sig")
    raise ValueError("Supported formats: PDF, DOCX, TXT, MD")

def chunk_text(text, chunk_size=1100, overlap=160):
    text = " ".join(text.split())
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        # Prefer ending on a sentence/space boundary.
        if end < len(text):
            boundary = max(text.rfind(". ", start, end), text.rfind("; ", start, end))
            if boundary > start + chunk_size * 0.55:
                end = boundary + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def export_text(source, output):
    import json
    try:
        text = load_document(source)
        if len(text) > 200_000:
            raise ValueError("Shorten the resume to under 200,000 characters.")
        result = {"text": text}
    except ValueError as error:
        result = {"error": str(error)[:160]}
    except Exception:
        result = {"error": "Cannot read this file. Check its format or export it as text."}
    Path(output).write_text(json.dumps(result), encoding="utf-8")


def isolated_text(source):
    """A failing native PDF parser must not bring down the UI."""
    import json
    import subprocess
    import sys
    import tempfile
    if Path(source).suffix.lower() not in {".pdf", ".docx"}:
        return load_document(source)
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "result.json"
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--read-resume"]
        else:
            python = (Path(sys.executable).with_name("python.exe")
                      if getattr(sys, "assistant_portable", False) else sys.executable)
            command = [str(python), str(Path(__file__).resolve())]
        try:
            subprocess.run([*command, str(Path(source).resolve()), str(output)],
                           timeout=30, check=True, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            result = json.loads(output.read_text(encoding="utf-8"))
        except (subprocess.SubprocessError, OSError, ValueError):
            raise ValueError("Document processing failed. Try exporting it as plain text.") from None
        if "error" in result:
            raise ValueError(result["error"])
        return result["text"]


if __name__ == "__main__":
    import sys
    export_text(sys.argv[1], sys.argv[2])
