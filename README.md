# PDF RAG Chatbot

Chat with your own documents. Upload a PDF, Word, CSV, TXT or Markdown file, ask questions, and get answers
that come **only from your file**, with the exact source passages shown below each answer.

Everything runs **locally and for free**: the language model runs on your computer with
[Ollama](https://ollama.com), so no API key is needed and your files never leave your machine.

> **Screenshots:** add 2-3 images here (chat with sources, MCQ test, Evaluation tab), for example
> `![Chat](docs/chat.png)`

---

## Features

- **Ask questions about your files** - answers stream in word by word, with the source passages listed below.
- **Multi-format upload** - PDF, DOCX, CSV, TXT, MD. Each browser session has its own private files.
- **Source highlighting** - open a source to see the passage with your question's keywords highlighted.
  PDFs show the real page (`report.pdf (page 3)`); other formats show `file.docx - Part 2`.
- **One-click helpers** - *Summarize this PDF*, *Give me key points*, *Create 5 questions*, answered from the selected file only.
- **MCQ Test Mode** - 10 multiple-choice questions from your file, a score with correct/wrong answers marked,
  a downloadable test PDF, and a history of your last 5 scores.
- **Compare two files** - what they have in common and the main differences.
- **Off-topic detection** - questions unrelated to your file get a clear message instead of a made-up answer.
- **Chat history** - saved chats in the sidebar (SQLite), with Copy / Like / Dislike / Forward on every answer.
- **Download chat as PDF** - the whole conversation, generated in the browser.
- **Voice input** - ask by speaking (Chrome / Edge, English or Urdu).
- **Evaluation dashboard** - measure how good the retrieval is (hit rate, MRR) and compare settings.

## How it works

```
UPLOAD:  file -> loader -> chunker -> embeddings -> Chroma (vector database)

QUESTION: question -> embedding -> similarity search (top-k chunks)
                   -> relevance check
                   -> Ollama (qwen2.5) answers using only those chunks
                   -> streamed answer + highlighted sources
```

1. **Load** - text is extracted from the file (PDF pages, DOCX paragraphs and tables, CSV rows).
2. **Chunk** - text is split into ~800-character chunks with 150 characters of overlap.
3. **Embed** - each chunk becomes a vector with `all-MiniLM-L6-v2` and is stored in Chroma.
4. **Retrieve** - the question is embedded and the most similar chunks are found (cosine similarity).
5. **Generate** - the chunks and the question go to the local LLM, which is told to answer only from them.

## Tech stack

| Part | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn |
| LLM | Ollama (`qwen2.5:3b`; `qwen2.5:1.5b` also works) |
| Embeddings | sentence-transformers (`all-MiniLM-L6-v2`) |
| Vector database | Chroma |
| File parsing | pypdf, built-in XML / CSV parsing |
| Chat history & scores | SQLite |
| Frontend | HTML, CSS, vanilla JavaScript (no framework) |

## Getting started

### Prerequisites

- Python 3.12
- [Ollama](https://ollama.com) installed and running
- About 8 GB of RAM for `qwen2.5:3b`

### Install

```bash
git clone https://github.com/YOUR-USERNAME/rag-chatbot.git
cd rag-chatbot

python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r requirements.txt
ollama pull qwen2.5:3b
```

Set the model name in `src/config.py`:

```python
LLM_MODEL = "qwen2.5:3b"
```

### Run

```bash
uvicorn app.server:app --reload
```

Open **http://127.0.0.1:8000**, upload a file and start asking questions.

### Optional: index a default library

Put files in `data/raw/` and run the ingest script to build the default library:

```bash
python -m scripts.ingest
```

Files uploaded in the browser work without this step.

## Evaluation

The **Evaluation** tab shows how well the search finds the right passage.

```bash
python -m eval.make_dataset                       # builds questions from your documents (needs Ollama)
python -m eval.evaluate_retrieval --top-k 1 3 5   # measures retrieval for k = 1, 3, 5
```

| Metric | Meaning |
|---|---|
| `hit_rate` | The correct file **and** page was in the top-k results |
| `source_hit_rate` | The correct file was in the top-k results |
| `mrr` | Mean reciprocal rank: the higher the correct chunk ranks, the higher the score |

**My results:**

| top_k | hit_rate | source_hit_rate | mrr |
|---|---|---|---|
| 1 | _fill in_ | _fill in_ | _fill in_ |
| 3 | _fill in_ | _fill in_ | _fill in_ |
| 5 | _fill in_ | _fill in_ | _fill in_ |

## Project structure

```
app/server.py           FastAPI server and API endpoints
src/
  config.py             settings (chunk size, model, top-k)
  loader.py             PDF / DOCX / CSV / TXT / MD readers
  chunker.py            text splitting
  embeddings.py         text -> vectors
  vector_store.py       Chroma search and storage
  uploads.py            indexes uploaded files
  pipeline.py           retrieval + answer flow
  generator.py          talks to Ollama (streaming)
  translator.py         Urdu question -> English for search
  mcq.py                MCQ test generation
  chat_store.py         SQLite: chats, feedback, test scores
web/                    index.html, style.css, script.js
eval/                   evaluation scripts and results
scripts/ingest.py       indexes the default library
```

## Configuration

| Setting | File | Default |
|---|---|---|
| `LLM_MODEL` | `src/config.py` | `qwen2.5:3b` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `src/config.py` | 800 / 150 |
| `TOP_K` | `src/config.py` | 4 |
| `MIN_RELEVANCE` (off-topic limit) | `src/pipeline.py` | 0.18 |
| `SUMMARY_CHUNKS` | `src/pipeline.py` | 8 |

## Known limitations

- **Roman Urdu is not supported.** Small local models write it poorly. Questions in English work best;
  Urdu-script questions are translated to English for search and answered in Urdu with the English answer shown too.
- Scanned (image-only) PDFs have no extractable text, so they cannot be answered (no OCR yet).
- Old `.doc` files are not supported; save them as `.docx`.
- A small local model can sometimes give an incomplete answer, and MCQ tests may have fewer than 10 questions.
- DOCX, TXT and CSV files have no real page numbers, so sources show `Part N`.
- Voice input needs an internet connection (browser speech service).

## Roadmap

- Spoken answers (text-to-speech)
- A larger model or an online API for better Urdu
- OCR for scanned PDFs
- Judging answer quality, not only retrieval
- Docker and online deployment

## Author

Author: Hajra Javed Awan

GitHub: GitHub
---
## Connect with Me
[LinkedIn](https://www.linkedin.com/in/hajra-javed-awan-589925408/)
