# Deal Intelligence Agent

**Your Intelligent AI Sales & Revenue Copilot** — built with **HTML5, CSS3, Vanilla JavaScript, Browser Web Speech API**, **Python 3.13 + FastAPI**, **SQLite + SQLAlchemy ORM**, **Google Gemini AI (`google-genai`)**, and **Hindsight AI Long-Term Memory (`hindsight-client`)**.

## Technology Stack

- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Fetch API, Browser Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition` + `SpeechSynthesis`), pure SVG charts (zero Node.js or frontend frameworks).
- **Backend**: Python 3.13, FastAPI, REST APIs.
- **Database**: SQLite, SQLAlchemy ORM.
- **AI Reasoning**: Google Gemini API (`google-genai`).
- **Long-Term Memory**: Hindsight AI (`hindsight-client`) with SQLite fallback.

---

## Project Structure

```text
deal-intelligence-agent/
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── styles.css
│   └── js/
│       ├── api.js
│       ├── charts.js
│       ├── voice.js
│       └── app.js
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── routes/
│   │   └── services/
│   │       ├── ai_service.py
│   │       ├── memory_service.py
│   │       ├── deal_intelligence.py
│   │       └── voice_service.py
│   ├── tests/
│   ├── requirements.txt
│   ├── .env
│   └── .env.example
├── .gitignore
└── README.md
```

---

## Setup & Execution

### 1. Configure Environment Variables

Copy `backend/.env.example` to `backend/.env` and insert your keys:

```env
GEMINI_API_KEY=PASTE_NEW_GEMINI_API_KEY_HERE
GEMINI_MODEL=gemini-2.5-flash

HINDSIGHT_API_KEY=PASTE_NEW_HINDSIGHT_API_KEY_HERE
HINDSIGHT_BASE_URL=https://api.hindsight.ai

DEMO_MODE=false
```

> **Security:** API keys live strictly in `backend/.env` (excluded by `.gitignore`) and are never printed or exposed to the frontend.

### 2. Run the Application (Backend + Frontend)

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

> **Note:** Always run SQLite-backed deployments with `--workers 1` (single worker) so concurrent requests share SQLite WAL mode without write lock contention.

FastAPI serves both the REST API (`/api/*`, `/health`, `/docs`) and the pure HTML/CSS/JS frontend at:

- **Application UI**: `http://127.0.0.1:8000/`
- **API Docs**: `http://127.0.0.1:8000/docs`

*(Optional)* You can also serve `frontend/` separately via `python -m http.server 5173` inside `frontend/` and open `http://127.0.0.1:5173/`.

---

## Running Tests

```powershell
.\backend\.venv\Scripts\pytest.exe backend/tests/test_api.py -v
```
