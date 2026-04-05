# Autonomous Hiring Agent (Submission Build)

This project implements an end-to-end autonomous hiring pipeline for high-volume roles:

`ACCESS -> INTELLIGENCE -> ENGAGEMENT -> ANTI-CHEAT -> SELF-LEARNING -> INTEGRATION`

It is designed to be reviewed as a practical prototype with production-oriented architecture, explicit failure handling, and test coverage.

## 1) What Was Built

### ACCESS
- Internshala connector using Playwright for authenticated navigation + pagination extraction.
- Defensive anti-bot detection and fail-closed behavior.
- Structured debug logs (`logs/access_debug.jsonl`) for reproducible failure evidence.

### INTELLIGENCE
- Candidate scoring engine with transparent weighted features.
- Penalties for weak/fake signals (empty/fake GitHub, low-quality answers, generic AI phrasing).
- Tiered outputs: `Fast-Track`, `Standard`, `Review`, `Reject`.

### ENGAGEMENT
- Multi-round conversation engine with contextual follow-ups.
- Threaded email transport (SMTP/IMAP) + console fallback.
- Decision logic adapts next question based on response quality.

### ANTI-CHEAT
- Ensemble similarity detection:
  - lexical similarity
  - structure/sentence-shape similarity
  - embedding similarity (OpenAI with local fallback)
  - stylometry similarity
- Replay simulation: compares candidate response against a pool of AI-style reference answers.
- Copy-ring detection and timing-risk strikes.

### SELF-LEARNING
- Persistent knowledge base (SQLite) storing candidates, scores, decisions, messages, assessments.
- Periodic learning analysis to find predictive patterns.
- Weight update suggestions generated automatically.

### INTEGRATION
- Orchestrator running the full loop with retries and partial-failure tolerance.
- Durable queue worker with idempotency keys, retry/backoff, dead-letter states.
- Multi-channel abstraction (email + WhatsApp + Internshala chat adapter).
- Optional health endpoint for always-on deployment.

## 2) Evaluator Summary

### What Worked
- Full pipeline runs end-to-end in mock mode.
- Candidate ranking output is generated with score breakdown.
- Automated outbound round flow works (email channel and queued delivery).
- Anti-cheat and learning modules run inside orchestration loop.
- Queue retries/dead-letter logic is implemented and tested.
- Test suite passes.

### What Failed / Known Boundaries
- No unsafe CAPTCHA bypass is implemented for Internshala login.
- If anti-bot challenge appears, connector logs event and exits safely.
- Live channel operation requires real credentials/session artifacts:
  - SMTP/IMAP creds for email
  - WhatsApp Cloud API creds and webhook setup
  - authorized Playwright storage-state file for Internshala chat

### Next Steps
1. Run controlled live pilot with real recruiter inbox and staging WhatsApp number.
2. Replace SQLite with Postgres + worker concurrency scaling.
3. Add richer semantic anti-cheat models and calibration on historical hire outcomes.
4. Add recruiter dashboard for review/override and audit trails.

## 3) Quick Run

```bash
pip install -r requirements.txt
python -m autohire.cli run-once
python -m unittest discover -s tests -v
```

Optional continuous run:

```bash
python -m autohire.cli run-forever
```

## 4) Key Files

- Orchestrator: `autohire/integration/orchestrator.py`
- Queue worker: `autohire/integration/worker.py`
- Channel adapters: `autohire/integration/channels.py`
- Anti-cheat detector: `autohire/anti_cheat/detector.py`
- Scoring engine: `autohire/intelligence/scorer.py`
- Access runbook: `docs/ACCESS_RUNBOOK.md`
- Production runbook: `docs/PRODUCTION_RUNBOOK.md`
- Submission summary: `docs/SUBMISSION_SUMMARY.md`

## 5) Compliance Note

This code is intended for authorized access only.
If platform anti-bot controls block automation, use approved integration routes or explicit platform permission.
