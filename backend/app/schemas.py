from pydantic import BaseModel, Field, field_validator
from typing import List
from typing import Optional


class ChatRequest(BaseModel):
    year: str = Field(max_length=100)
    major: str = Field(max_length=200)
    question: str = Field(min_length=1, max_length=2000)
    history: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("question")
    @classmethod
    def question_must_have_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class ResourceItem(BaseModel):
    name: str
    type: str
    description: str
    url: str
    score: int
    why_matched: str


class SearchResponse(BaseModel):
    results: List[ResourceItem]


class ChatResourceItem(BaseModel):
    name: str
    type: str
    description: str
    url: str
    why_matched: str


class ChatResponse(BaseModel):
    answer: str
    resources: List[ChatResourceItem]
