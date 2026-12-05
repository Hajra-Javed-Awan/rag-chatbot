import csv
import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pypdf import PdfReader
from src.config import DATA_DIR

# Jin files ko chatbot padh sakta hai
SUPPORTED_EXT = {".pdf", ".docx", ".csv", ".txt", ".md"}
MAX_CSV_ROWS = 5000  # bahut bari CSV ko index karna slow hota hai


def load_pdf(path: Path):
    """PDF ka har page alag document banata hai (page number ke saath)."""
    docs = []
    reader = PdfReader(str(path))
    for page_num, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            docs.append({
                "text": text,
                "metadata": {"source": path.name, "page": page_num},
            })
    return docs


def load_text(path: Path):
    """txt / md file ko ek document ki tarah load karta hai."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.strip():
        return []
    return [{"text": text, "metadata": {"source": path.name, "page": 1}}]


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _para_text(p):
    """Word ke ek paragraph ka text (tab aur line-break samet)."""
    parts = []
    for node in p.iter():
        if node.tag == _W + "t" and node.text:
            parts.append(node.text)
        elif node.tag == _W + "tab":
            parts.append("\t")
        elif node.tag in (_W + "br", _W + "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def load_docx(path: Path):
    """Word (.docx) file: paragraphs aur tables ka text. Koi extra library nahi chahiye."""
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError("This is not a valid .docx file. Old .doc files are not supported: open it in Word and use Save As -> .docx.")

    body = root.find(_W + "body")
    lines = []
    for child in body if body is not None else []:
        if child.tag == _W + "p":
            t = _para_text(child)
            if t:
                lines.append(t)
        elif child.tag == _W + "tbl":
            for row in child.iter(_W + "tr"):
                cells = []
                for cell in row.findall(_W + "tc"):
                    ct = " ".join(x for x in (_para_text(p) for p in cell.iter(_W + "p")) if x)
                    cells.append(ct)
                if any(cells):
                    lines.append(" | ".join(cells))
    text = "\n".join(lines)
    if not text.strip():
        return []
    return [{"text": text, "metadata": {"source": path.name, "page": 1}}]


def _read_csv_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):  # Excel "Unicode Text" (UTF-16 with BOM)
        return raw.decode("utf-16", errors="ignore")
    for enc in ("utf-8-sig", "cp1252"):  # Excel ki ANSI CSV aksar cp1252 hoti hai
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("latin-1", errors="ignore")


def load_csv(path: Path):
    """CSV: har row ko 'column: value | column: value' line banata hai (sawal-jawab ke liye behtar)."""
    text = _read_csv_text(path)
    if not text.strip():
        return []
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []

    header = [h.strip() for h in rows[0]]
    body = rows[1:MAX_CSV_ROWS + 1]
    lines = ["Columns: " + ", ".join(h for h in header if h)]
    for r in body:
        pairs = []
        for i, cell in enumerate(r):
            cell = cell.strip()
            if not cell:
                continue
            name = header[i] if i < len(header) and header[i] else f"column {i + 1}"
            pairs.append(f"{name}: {cell}")
        if pairs:
            lines.append(" | ".join(pairs))
    if len(rows) - 1 > MAX_CSV_ROWS:
        lines.append(f"(Only the first {MAX_CSV_ROWS} rows were loaded.)")
    return [{"text": "\n".join(lines), "metadata": {"source": path.name, "page": 1}}]


def load_file(path: Path):
    """File ki type dekh kar sahi loader chalata hai."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(path)
    if suffix == ".docx":
        return load_docx(path)
    if suffix == ".csv":
        return load_csv(path)
    if suffix in (".txt", ".md"):
        return load_text(path)
    raise ValueError("Only PDF, DOCX, CSV, TXT and MD files are supported.")


def load_documents(data_dir: Path = DATA_DIR):
    """data folder ki saari supported files load karta hai."""
    all_docs = []
    for path in sorted(data_dir.rglob("*")):
        if path.suffix.lower() in SUPPORTED_EXT:
            all_docs.extend(load_file(path))
    return all_docs


if __name__ == "__main__":
    docs = load_documents()
    print(f"Total documents (pages) loaded: {len(docs)}")
    for d in docs[:3]:
        print("-" * 50)
        print(d["metadata"])
        print(d["text"][:200])