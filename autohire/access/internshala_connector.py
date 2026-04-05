from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from autohire.access.base import AccessError, PlatformConnector
from autohire.config import AccessConfig
from autohire.models import CandidateApplication


class InternshalaConnector(PlatformConnector):
    """
    Browser automation connector for Internshala employer flows.

    Notes:
    - This class intentionally logs anti-bot failures and response metadata.
    - It does not implement unsafe CAPTCHA bypass behavior.
    """

    def __init__(self, config: AccessConfig, log_path: str = "logs/access_debug.jsonl") -> None:
        self.config = config
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def fetch_applications(self) -> list[CandidateApplication]:
        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise AccessError("Playwright is not installed. Run `pip install playwright`.") from exc

        applications: list[CandidateApplication] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.config.headless)
            context = browser.new_context()
            page = context.new_page()

            try:
                self._navigate_login(page)
                self._perform_login(page)
                self._navigate_to_applications(page)

                current_page_index = 1
                while current_page_index <= self.config.max_pages:
                    rows = self._extract_page_rows(page)
                    parsed = [self._parse_row(row) for row in rows]
                    applications.extend(parsed)
                    self._write_log(
                        {
                            "event": "page_extracted",
                            "page_index": current_page_index,
                            "row_count": len(parsed),
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                    )

                    moved = self._go_next(page)
                    if not moved:
                        break
                    current_page_index += 1
            except PlaywrightTimeoutError as exc:
                self._write_log(
                    {
                        "event": "timeout",
                        "timestamp": datetime.utcnow().isoformat(),
                        "error": str(exc),
                        "url": page.url,
                    }
                )
                raise AccessError(f"Timeout during access flow at {page.url}") from exc
            except Exception as exc:
                self._write_log(
                    {
                        "event": "unexpected_error",
                        "timestamp": datetime.utcnow().isoformat(),
                        "error": str(exc),
                        "url": page.url,
                    }
                )
                raise
            finally:
                context.close()
                browser.close()

        return applications

    def _navigate_login(self, page: Any) -> None:
        page.goto(self.config.internshala_login_url, wait_until="domcontentloaded", timeout=45000)
        self._write_log(
            {
                "event": "login_page_loaded",
                "url": page.url,
                "timestamp": datetime.utcnow().isoformat(),
            }
        )

    def _perform_login(self, page: Any) -> None:
        if not self.config.internshala_email or not self.config.internshala_password:
            raise AccessError("Missing INTERNSHALA credentials in env vars.")

        page.fill('input[type="email"]', self.config.internshala_email)
        page.fill('input[type="password"]', self.config.internshala_password)
        before = page.url
        page.click('button[type="submit"]')
        page.wait_for_timeout(5000)

        blocked = self._is_bot_challenge_present(page)
        if blocked:
            self._write_log(
                {
                    "event": "recaptcha_or_bot_challenge_detected",
                    "url": page.url,
                    "timestamp": datetime.utcnow().isoformat(),
                }
            )
            raise AccessError(
                "Login blocked by anti-bot challenge. Use approved platform integrations or a human-attended bootstrap."
            )

        if page.url == before:
            self._write_log(
                {
                    "event": "login_submission_no_navigation",
                    "url": page.url,
                    "timestamp": datetime.utcnow().isoformat(),
                }
            )

    def _navigate_to_applications(self, page: Any) -> None:
        page.goto(self.config.internshala_applications_url, wait_until="networkidle", timeout=45000)
        self._write_log(
            {
                "event": "applications_page_loaded",
                "url": page.url,
                "timestamp": datetime.utcnow().isoformat(),
            }
        )

    def _extract_page_rows(self, page: Any) -> list[dict[str, Any]]:
        return page.evaluate(
            """
() => {
  const rows = [];
  const candidates = Array.from(document.querySelectorAll('[data-candidate-id], .application_card, tr'));
  for (const node of candidates) {
    const text = (node.innerText || '').trim();
    if (!text) continue;
    const emailNode = node.querySelector('a[href^="mailto:"]');
    const githubNode = Array.from(node.querySelectorAll('a')).find(a => /github\\.com/i.test(a.href));
    const profileNode = Array.from(node.querySelectorAll('a')).find(a => /portfolio|behance|dribbble|linkedin/i.test(a.href));
    const nameNode = node.querySelector('.name, .applicant-name, strong, h3, h4') || node;
    rows.push({
      raw_text: text,
      candidate_id: node.getAttribute('data-candidate-id') || '',
      name: (nameNode.textContent || '').trim(),
      email: emailNode ? emailNode.getAttribute('href').replace('mailto:', '').trim() : '',
      github_url: githubNode ? githubNode.href : '',
      portfolio_url: profileNode ? profileNode.href : '',
    });
  }
  return rows;
}
"""
        )

    def _parse_row(self, row: dict[str, Any]) -> CandidateApplication:
        candidate_id = row.get("candidate_id", "").strip()
        if not candidate_id:
            candidate_id = f"internshala_{abs(hash(row.get('raw_text', '')))}"

        answers = {"raw": row.get("raw_text", "")[:2000]}

        return CandidateApplication(
            candidate_id=candidate_id,
            platform="internshala",
            name=row.get("name", "").strip(),
            email=row.get("email", "").strip() or None,
            phone=None,
            applied_at=None,
            experience_months=None,
            skills=[],
            screening_answers=answers,
            github_url=row.get("github_url", "").strip() or None,
            portfolio_url=row.get("portfolio_url", "").strip() or None,
            resume_text=row.get("raw_text", ""),
            metadata={"extracted": True},
        )

    def _go_next(self, page: Any) -> bool:
        next_selectors = [
            'a[rel="next"]',
            'button[aria-label="Next"]',
            '.pagination a.next',
            '.pagination button.next',
        ]
        for selector in next_selectors:
            next_btn = page.query_selector(selector)
            if next_btn and next_btn.is_enabled():
                next_btn.click()
                page.wait_for_timeout(1500)
                page.wait_for_load_state("domcontentloaded")
                return True
        return False

    def _is_bot_challenge_present(self, page: Any) -> bool:
        content = page.content().lower()
        markers = [
            "recaptcha",
            "captcha",
            "are you human",
            "security check",
            "unusual traffic",
        ]
        return any(m in content for m in markers)

    def _write_log(self, payload: dict[str, Any]) -> None:
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def debug_snapshot(self) -> dict[str, Any]:
        if not self.log_path.exists():
            return {"events": []}
        events = []
        with self.log_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return {"events": events}
