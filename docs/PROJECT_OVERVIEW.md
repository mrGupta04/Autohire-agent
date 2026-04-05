# Project Overview (First-Person)

I built this project to create an autonomous hiring pipeline that can handle high-volume applications from start to finish.

My goal was to make the system practical, testable, and transparent instead of just writing theoretical architecture notes. I implemented each major component as real code modules and wired them into one orchestrated flow.

## What I Built

### 1) Access
I built a connector layer with a mock connector for local testing and an Internshala-focused connector using Playwright.  
In the Internshala connector, I added:
- login flow handling
- pagination support
- candidate data extraction
- anti-bot challenge detection
- structured debug logging for failures

I intentionally made the access layer fail closed when anti-bot checks appear.

### 2) Intelligence (Scoring and Ranking)
I built a scoring engine that evaluates:
- technical skills
- answer quality
- GitHub quality
- consistency
- motivation

I also added penalties for weak or suspicious signals like fake/empty GitHub links, very low-quality answers, and common generic AI-style phrases.  
The output includes both score and tier (`Fast-Track`, `Standard`, `Review`, `Reject`) so the ranking is explainable.

### 3) Engagement
I implemented a multi-round engagement engine with contextual follow-up logic.

Depending on candidate replies, my system:
- asks deeper technical questions when answers are strong
- asks probing clarification questions when answers are vague
- handles code-based follow-ups
- continues threaded conversations using email transport

### 4) Anti-Cheat
I implemented an anti-cheat module that combines:
- lexical similarity
- structure/sentence-pattern similarity
- embedding similarity
- stylometry signals
- timing-based risk

I also added replay-based checking where the same prompt is compared against multiple reference AI-style responses, plus cross-candidate similarity checks for copy-ring detection.

### 5) Self-Learning
I created a persistent knowledge base (SQLite) to log:
- candidates
- scores
- inbound/outbound messages
- anti-cheat assessments
- pipeline decisions

I added a periodic analyzer that extracts patterns from previous interactions and suggests scoring weight updates.

### 6) Integration and Runtime Hardening
I connected all components into one orchestrator and added:
- queue-based outbound processing
- retry and backoff
- dead-letter handling
- optional health endpoint
- deployment assets (Docker + service config)

This lets the system run continuously with better reliability.

## What Is Completed

- End-to-end pipeline implementation is completed in code.
- Test suite runs successfully for the current prototype.
- Local dry-run flow works using the provided sample dataset.
- Deployment scaffolding is present for always-on execution.

## Known Limits

- I did not implement unsafe CAPTCHA bypassing.
- Live platform and channel operations still require real credentials/session state.
- SQLite is used for prototype speed; production scale should move to Postgres.

## Why I Structured It This Way

I prioritized modular design so each component can be improved independently without rewriting the whole system.  
I also prioritized explainability in scoring and decision logs, because hiring decisions need auditability, not just raw automation.
