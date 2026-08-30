from pathlib import Path

TEXT_EXTENSIONS = {".txt", ".py", ".js", ".java", ".cpp", ".c", ".h", ".cs", ".html", ".css", ".md"}
ALLOWED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf", ".docx"}


def allowed_file(filename):
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def extract_text(path):
    suffix = Path(path).suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return Path(path).read_text(encoding="utf-8", errors="ignore")
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        from docx import Document
        doc = Document(path)
        return "\n".join(p.text for p in doc.paragraphs)
    raise ValueError("Unsupported file type")


def clean_text(text):
    return " ".join((text or "").replace("\x00", " ").split())
