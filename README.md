# Document Studio

A session-based document assistant proof of concept for the AI Chatbot & Document Generation assignment. It provides a React workspace, FastAPI service, LangGraph conversation workflow, PostgreSQL/SQLite persistence, Office document inspection and editing, optional OpenAI/Tavily/Pinecone integrations, and DOCX/PPTX/XLSX exports.

Public source: [github.com/omkardhanwat/document-generation-platform](https://github.com/omkardhanwat/document-generation-platform). GitHub Actions builds the API and web Docker images and publishes them to GitHub Container Registry on pushes to `main` and version tags.

## Features

- Session-scoped chat history and uploaded files, persisted by SQLAlchemy in PostgreSQL or local SQLite.
- DOCX, PPTX and XLSX upload, structural inspection, source-grounded retrieval, and downloadable edited copies.
- DOCX/PPTX/XLSX generation and template editing. Edits can span differently formatted text runs while retaining surrounding Office objects and styles.
- LangGraph planner, researcher, document editor, writer and citation-verifier workflow; OpenAI, Tavily web search and Pinecone vector search are optional.
- Citation records are stored with assistant messages and shown in the conversation.
- Upload size and Office ZIP expansion limits, filename normalization, session/document scoping, and configurable CORS origins.

This is a demonstration POC, not a pixel-perfect Office rendering engine or a production multi-tenant service. Inspection reports Office object structure and styles exposed by the Python libraries. For DOCX it includes runs, heading styles, paragraph spacing, tables and borders, section dimensions/margins, headers/footers, and inline image dimensions. For PPTX it includes shape coordinates, text runs, tables, slide size, layouts and master placeholders. For XLSX it includes cell styles/borders, merged ranges, images, print settings, margins and column widths. Proprietary rendering details and every possible OOXML feature are not reproduced. Instruction-based editing uses exact source phrases proposed by the model and preserves the existing document structure; replacement text inherits the first affected run’s formatting. The API has no user authentication, so keep it on a trusted network.

## Requirements

- Python 3.11
- Node.js 22
- Docker Desktop (optional, for the PostgreSQL-backed compose setup)
- API keys are optional: `OPENAI_API_KEY` enables generated AI responses, `TAVILY_API_KEY` enables web research, and Pinecone requires `PINECONE_API_KEY`, `PINECONE_INDEX`, and an OpenAI key.

## Local setup

1. Create and activate a Python virtual environment, then install the backend dependencies:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and add any optional API keys. The API loads `.env` on startup; SQLite is used by default when `DATABASE_URL` is blank.
3. Start the API from the repository root:

   ```powershell
   uvicorn app.main:app --reload --app-dir backend
   ```

   The API and interactive schema are available at `http://127.0.0.1:8000` and `/docs`.

4. In a second terminal, start the UI:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

   Open `http://localhost:5173`.

## Docker Compose

Copy `.env.example` to `.env`, set a local PostgreSQL password, then run `docker compose up --build`. The UI is at `http://localhost:8080`; the API is at `http://localhost:8000`. Stop with `docker compose down`. Persistent database files are stored in the `postgres_data` volume.

## Usage

1. Open the UI; it creates a session and remembers its ID in browser local storage. Use the session menu to return to recent conversations or **New session** to start another isolated workspace.
2. Upload a `.docx`, `.pptx`, or `.xlsx` file (maximum 15 MB). Review the structure report and extracted text.
3. Ask questions in chat. Uploaded file excerpts are retrieved for the current session. Ask for web research to use Tavily when configured. Replies can be copied into the draft panel.
4. To edit a template, select it in the library and use either the exact-text replacement controls or give chat an instruction such as `Make the executive summary more concise`. With `OPENAI_API_KEY`, the editor agent proposes exact changes from the selected document, then saves a formatted edited copy. The source remains unchanged. `Replace "old text" with "new text"` works without an AI key.
5. Enter a title and draft, choose Word, PowerPoint or Excel, and generate a downloadable artifact.

Without an OpenAI key, chat returns a local-mode response or retrieved excerpts; instruction-based semantic edits require the key. Without Tavily, web research is reported as unavailable rather than presented as sourced. Without Pinecone, uploaded-document retrieval uses local keyword ranking. Configure `CORS_ORIGINS` when hosting the UI on a different origin.

## API overview

- `POST /api/sessions`, `GET /api/sessions` (recent sessions), `GET /api/sessions/{id}`, `DELETE /api/sessions/{id}`
- `POST /api/sessions/{id}/chat` (optional `document_id` associates questions and edit instructions with a selected document)
- `POST /api/sessions/{id}/documents`, `GET /api/sessions/{id}/documents`
- `GET /api/sessions/{id}/documents/{document_id}` and `/download`
- `PATCH /api/sessions/{id}/documents/{document_id}` with `{ "replacements": [{ "find": "old", "replace": "new" }] }`
- `POST /api/sessions/{id}/generate` with `{ "title": "...", "content": "...", "format": "docx|pptx|xlsx" }`
- `GET /api/health`

## Samples and project layout

Run `python scripts/create_samples.py` to create three sample Office templates and three generated outputs under `samples/`. `backend/app/documents.py` handles Office inspection, editing and generation; `workflow.py` defines the LangGraph; `rag.py` provides document retrieval and optional Pinecone indexing; `database.py` defines persisted session, message and document records.

## Configuration

The root `requirements.txt` installs the backend dependency list in `backend/requirements.txt`. See `.env.example` for all supported settings. `DATABASE_URL` defaults to a local SQLite file and may be set to a PostgreSQL SQLAlchemy URL. Keep secrets in `.env`; never commit API keys.

## Assignment demonstration checklist

- Run the local UI and API or the Docker Compose stack.
- Upload sample files from `samples/templates`, inspect their analysis, ask a document question, make a replacement edit, and generate each output format.
- For web citations, configure Tavily; for AI drafting and Pinecone semantic search, configure OpenAI and Pinecone.
- The app can be run as a Docker Compose deployment; API keys must be configured in `.env` for AI and web features.
