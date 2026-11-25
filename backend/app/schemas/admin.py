from pydantic import BaseModel


class DailyCount(BaseModel):
    date: str
    questions: int
    no_match: int


class TopDocument(BaseModel):
    document_id: str
    filename: str
    citations: int


class UsageStats(BaseModel):
    window_days: int
    users_total: int
    users_active: int
    documents_total: int
    documents_by_status: dict[str, int]
    documents_by_type: dict[str, int]
    chunks_total: int
    questions_total: int
    answer_modes: dict[str, int]
    no_match_rate: float
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    retrieval_p50_ms: int | None
    feedback_up: int
    feedback_down: int
    daily: list[DailyCount]
    top_documents: list[TopDocument]
