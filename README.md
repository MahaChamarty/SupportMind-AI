# SupportMind AI

### Memory-Powered Customer Support Agent

Built for HackWithHyderabad 4.0 — Agentic AI Hackathon.

## Overview

SupportMind AI is an agentic customer support prototype that uses persistent Hindsight Cloud memory to recall previous customer issues, learn communication preferences, and personalize support across separate conversations. CloudDesk CRM and the customer profiles are synthetic demonstration data.

## Features

- Streamlit dashboard with customer and support metrics.
- Customer-specific conversations and persistent memory banks.
- Hindsight retain, recall and reflect operations.
- Groq-powered personalized responses.
- Memory Insights, audit log and with-memory versus without-memory comparisons.
- Grounding checks, safe fallback responses and honest API failure reporting.
- SQLite for local customer metadata and conversation history, not as a replacement for Hindsight memory.

## Technology stack

| Component | Technology |
|---|---|
| Frontend | Python, Streamlit |
| LLM | Groq — `openai/gpt-oss-120b` |
| Persistent memory | Hindsight Cloud, `hindsight-client` |
| Supporting database | SQLite |
| Configuration | python-dotenv |
| Testing | pytest, Streamlit AppTest |
| Development | Google Antigravity |

## Architecture

```mermaid
flowchart TD
    A[Customer message] --> B[Support agent]
    B --> C[Hindsight recall: customer-specific bank]
    C --> D[Grounded context and verified demo knowledge]
    D --> E[Groq LLM]
    E --> F[Response validation and safe fallback]
    F --> G[Customer response]
    F --> H[Hindsight retain]
    G --> I[SQLite conversation history]
    C --> J[Memory Insights]
    H --> J
```

## Installation (Windows CMD)

Open CMD in the project folder after downloading or cloning this repository.

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
notepad .env
```

Configure your own credentials in `.env`:

```dotenv
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
SQLITE_DB_PATH=data/supportmind.db
APP_ENV=development
REQUEST_TIMEOUT_SECONDS=45
```

Obtain credentials from [Groq](https://console.groq.com/keys) and [Hindsight Cloud](https://ui.hindsight.vectorize.io/). Verify the endpoint and model availability for your account.

Run the application:

```bat
streamlit run app.py
```

Open http://localhost:8501 and select **Re-verify Connections** in the sidebar.

## API key validity and expiration notice

The original demonstration credentials were configured on **17 December 2026**. The project adopts a planned one-calendar-month credential rotation window.

| API service | Configuration date | Planned expiry / rotation date |
|---|---|---|
| Groq API | 17 December 2026 | 17 January 2027 |
| Hindsight Cloud API | 17 December 2026 | 17 January 2027 |

**Important:** 17 January 2027 is the planned rotation date, not a verified provider-enforced expiration date. Actual key expiration, revocation, quotas and service availability depend on provider settings. The application does not automatically enforce this date. Rotate or revoke the demonstration keys by the planned date and replace them with valid credentials in `.env`. Reviewers should use their own API keys.

Never commit `.env`, API keys, `.venv`, local databases or sensitive logs to GitHub. Keep `.env.example` limited to placeholders.

## Demo walkthrough

1. Select Alex Morgan and start a new conversation.
2. Send: “My email integration stopped syncing. I prefer answers with a maximum of three short steps. Please remember this preference.”
3. Verify successful retention in Hindsight.
4. Start another conversation for the same customer and confirm the chat is empty.
5. Ask: “Do you remember my previous email integration issue and how I prefer you to respond?”
6. Open Memory Insights to inspect retrieved memories, Reflect synthesis and retention status.
7. Switch to a different demo customer to demonstrate customer-specific memory isolation.

Do not mark an issue resolved unless the customer confirms the resolution. Seeded demo memories must be distinguished from actual interactions.

## Demo customers

| Customer | Demo issue | Communication preference |
|---|---|---|
| Alex Morgan | Email integration not syncing | Short, direct instructions |
| Priya Sharma | Duplicate customer records | Detailed step-by-step instructions |
| Daniel Carter | Slow dashboard | Concise technical explanations |

## Testing and verification

```bat
.venv\Scripts\python.exe -m pytest tests -v
```

Reported development results on 17 December 2026:

- 18 automated tests passed, with no failures or skipped tests.
- Live Groq response generation and Hindsight retain, recall and reflect succeeded.
- Live two-conversation AppTest verified separate conversations and memory retrieval.
- Customer isolation was verified in a live diagnostic test.
- Manual Memory Insights displayed 17 retrieved entries and successful retention.

These are historical development results, not a guarantee of future API availability. Run the tests in your own environment to reproduce them.

## Project structure

```text
app.py
requirements.txt
.env.example
.gitignore
.streamlit/
assets/
components/
src/
tests/
```

## Limitations

- Requires internet access and valid Groq and Hindsight credentials.
- API latency, credits and rate limits may affect responses.
- Synthetic CRM guidance is for demonstration, not official product documentation.
- Grounding safeguards reduce but do not eliminate hallucinations.
- Full browser-level persistence after restarting with newly retained memories has not been manually verified; fresh-client and separate-conversation live tests were reported successful.
- The prototype is not intended for production use with sensitive customer information.

## Official resources

- [Hindsight documentation](https://hindsight.vectorize.io/)
- [Hindsight SDK repository](https://github.com/vectorize-io/hindsight)
- [Groq documentation](https://console.groq.com/docs)
- [Streamlit documentation](https://docs.streamlit.io/)

---

SupportMind AI — Customer support that learns from previous interactions.
