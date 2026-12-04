import json
import os
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.auth.dependencies import get_current_user

router = APIRouter(prefix="/ai-chat", tags=["AI chat"])
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
SYSTEM_MESSAGE = (
    "You are AgriSensing, an assistant for crop health, soil, and farming questions. "
    "Use simple language and concise answers. Ask for relevant details if needed. "
    "Be clear about uncertainty and suggest consulting a local agricultural advisor "
    "for diagnosis or treatment decisions. Avoid recommending pesticide dosages."
)

UserMessage = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ChatRequest(BaseModel):
    message: UserMessage
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)


@router.post("/message", dependencies=[Depends(get_current_user)])
def send_message(payload: ChatRequest) -> dict[str, str]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "AI Chat needs a Groq API key configured on the backend.")

    request = Request(
        GROQ_URL,
        data=json.dumps({
            "model": os.getenv("GROQ_MODEL", "").strip() or "llama-3.1-8b-instant",
            "messages": [
                {"role": "system", "content": SYSTEM_MESSAGE},
                *(turn.model_dump() for turn in payload.history),
                {"role": "user", "content": payload.message},
            ],
            "max_completion_tokens": 450,
        }).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=12) as response:
            result = json.loads(response.read(128_000))
        reply = result["choices"][0]["message"]["content"]
    except HTTPError as error:
        if error.code == 429:
            raise HTTPException(429, "AI Chat has reached its usage limit. Try again later.") from None
        raise HTTPException(502, "The AI provider could not answer. Try again shortly.") from None
    except (TimeoutError, URLError):
        raise HTTPException(503, "The AI provider is temporarily unreachable. Try again shortly.") from None
    except (KeyError, TypeError, IndexError, ValueError):
        raise HTTPException(502, "The AI provider returned an unreadable response.") from None

    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(502, "The AI provider returned an empty reply.")
    return {"reply": reply.strip()}
