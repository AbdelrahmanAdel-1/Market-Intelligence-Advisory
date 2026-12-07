"""
Option B: an LLM (e.g. Qwen) prompted to rate sentiment towards one company and
answer in JSON.   Owner: <team member>

TODO
- Fix the prompt below, then never edit it silently: any change = new `version`.
- Temperature 0. Parse JSON strictly; invalid output -> guardrail failure, not a guess.
"""
from egx_mi.nlp.sentiment.base import SentimentModel, SentimentResult

PROMPT = """أنت محلل مالي. اقرأ الخبر التالي وحدد أثره على شركة "{company}" فقط.
Return ONLY JSON: {{"label": "negative|neutral|positive", "score": -1..1, "confidence": 0..1,
"about_company": true|false}}

العنوان: {title}
النص: {body}
"""


class LLMSentiment(SentimentModel):
    model_name = "llm-prompt"
    version = "0.0"

    def score(self, title: str, body: str, company_name: str) -> SentimentResult:
        raise NotImplementedError
