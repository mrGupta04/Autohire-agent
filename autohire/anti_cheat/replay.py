from __future__ import annotations

from autohire.anti_cheat.reference_answer import ReferenceAnswerGenerator


class ReplaySimulator:
    """
    Builds a pool of synthetic AI-style answers for a question.

    The detector compares candidate answers against multiple generated variants
    to reduce false negatives from single-reference matching.
    """

    def __init__(self, model: str = "gpt-4.1-mini") -> None:
        self.generator = ReferenceAnswerGenerator(model=model)

    def generate_pool(self, question: str, n: int = 3) -> list[str]:
        seeds = [
            "Keep it concise and polished.",
            "Use a structured 3-step format with tradeoffs.",
            "Answer with clear sections and a summary.",
            "Write like a top-performing candidate with formal style.",
            "Use practical engineering language and metrics.",
        ]
        pool: list[str] = []
        for i in range(max(1, n)):
            prompt = f"{question}\n\nStyle seed: {seeds[i % len(seeds)]}"
            text = self.generator.generate(prompt).strip()
            if text:
                pool.append(text)
        # Deduplicate while preserving order.
        deduped: list[str] = []
        seen: set[str] = set()
        for item in pool:
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        return deduped
