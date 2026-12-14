# Setup & Deployment Instructions

## Prerequisites
- Python 3.12+ (verified on Python 3.15.2)
- Node.js 20+ and npm (only required if modifying/rebuilding the React frontend)
- Optional: `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` (the platform works out-of-the-box without external keys using the built-in `local-reasoning-v1` engine)

---

## 1. Local Setup (Windows PowerShell)

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install Python dependencies
.\.venv\Scripts\pip.exe install -r requirements.txt

# 3. Configure environment (optional API key)
Copy-Item .env.example .env

# 4. Build frontend (already prebuilt in frontend/dist, rebuild if editing UI)
cd frontend
npm install
npm run build
cd ..
```

## 2. Run the Application

```powershell
.\.venv\Scripts\python.exe -m uvicorn agent_platform.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser.

---

## 3. Run Tests & Evaluations

```powershell
# Platform, RBAC, and all 5 Mandatory Scenario integration tests
.\.venv\Scripts\python.exe -m pytest tests/ -v

# Sandbox baseline tests (dashboard & whatsapp intentionally demonstrate failing defects until patched in isolated worktrees)
.\.venv\Scripts\python.exe -m pytest sandbox_app/tests/test_dialer.py -v

# Run AI Evaluation Framework
.\.venv\Scripts\python.exe -m evals.runner

# Run CLI demo script generating full trace transcript
.\.venv\Scripts\python.exe -m scripts.run_demo_scenarios
```

---

## 4. Docker Deployment

```bash
docker compose up --build
```
Then visit **http://localhost:8000**.
