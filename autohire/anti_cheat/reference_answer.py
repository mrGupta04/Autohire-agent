from __future__ import annotations

import os


class ReferenceAnswerGenerator:
    """
    Generates a neutral baseline response for similarity comparison.

    If OPENAI_API_KEY is present and openai package is installed, it uses a live model.
    Otherwise, it falls back to a deterministic template answer.
    """

    def __init__(self, model: str = "gpt-4.1-mini") -> None:
        self.model = model

    def generate(self, question: str) -> str:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if api_key:
            live = self._generate_with_openai(question, api_key)
            if live:
                return live
        return self._fallback_answer(question)

    def _generate_with_openai(self, question: str, api_key: str) -> str:
        try:
            from openai import OpenAI
        except ImportError:
            return ""
        try:
            client = OpenAI(api_key=api_key)
            response = client.responses.create(
                model=self.model,
                input=[
                    {
                        "role": "system",
                        "content": "Provide a concise, polished candidate-style response in 180 words.",
                    },
                    {"role": "user", "content": question},
                ],
            )
            text = response.output_text or ""
            return text.strip()
        except Exception:
            return ""

    @staticmethod
    def _fallback_answer(question: str) -> str:
        return (
            "First, I would clarify the problem constraints and define expected outcomes. "
            "Second, I would compare two feasible approaches with tradeoffs on complexity, reliability, and speed. "
            "Third, I would implement a minimal version, measure key metrics, and iterate based on failure cases. "
            f"My response would stay grounded in the question: {question[:120]}."
        )
