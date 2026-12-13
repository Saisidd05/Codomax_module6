# Nexa AI — Capstone Edition

**Author:** Sai Siddharth N

Nexa AI is a full-stack Generative AI assistant built with **Google Gemini (`google-genai`)**, **FastAPI + SSE**, **Streamlit**, **ChromaDB RAG**, and **Native Gemini Tool Calling**.

## Architecture Diagram

```mermaid
flowchart TD
    U["User (Web UI / Streamlit)"] --> API["FastAPI (main.py) / Streamlit (app.py)"]
    API --> LLM["Gemini LLM Service (llm_service.py)"]
    LLM -->|"Native Function Calling"| AGENT["Tool-Calling Agent Loop"]
    AGENT -->|"RAG Retrieval"| RAG["NexaRAGService (ChromaDB + SentenceTransformers)"]
    AGENT -->|"Live & Utility Tools"| TOOLS["Weather, Time, News, FX, Crypto, Wiki, Calculator, Text Analyzer"]
    RAG -->|"Cited Excerpts"| LLM
    TOOLS -->|"Structured JSON"| LLM
    LLM -->|"SSE Stream / Structured JSON"| U
```

## Key Capstone Capabilities

- **LLM API & Streaming:** Real-time SSE streaming (`POST /api/chat/stream`) and `st.write_stream`, exponential-backoff retries, error classification, and token/USD budget tracking.
- **Prompt Engineering:** Configurable system instructions, `temperature`, `top_p`, and schema-enforced Structured JSON outputs (`StructuredReply`).
- **RAG Pipeline (`rag/rag_service.py`):** Upload `.pdf` and `.txt` files, extract and chunk text with overlap, generate `all-MiniLM-L6-v2` embeddings, and persist vectors in ChromaDB (`chroma_db/`) with SHA-256 deduplication.
- **Native Tool-Calling Agent (`live_tools.py`):** 9 registered tools (`search_documents`, `calculate` via AST, `analyze_text`, `get_current_datetime`, `get_live_weather`, `search_live_news`, `get_exchange_rate`, `get_crypto_price`, `search_wikipedia`) with step-by-step execution traces.

## Run Locally (Windows 10/11)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Set `GEMINI_API_KEY` in `.env`, then run either interface:

```powershell
# FastAPI + SSE Web UI (http://127.0.0.1:8000)
uvicorn main:app --reload

# Streamlit UI (http://localhost:8501)
streamlit run app.py
```

## Run Tests

```powershell
pytest -v
```
