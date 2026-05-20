"""FastAPI backend — exposes pipeline as REST + SSE endpoints."""
import asyncio
import json
import uuid
from typing import Optional

import structlog
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from graph.pipeline import run_support_pipeline, stream_support_pipeline
import config

log = structlog.get_logger()
app = FastAPI(title="GCP Support Agents", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    customer_id: str = "anonymous"
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    session_id: str
    response: str
    intent: str
    ticket_id: Optional[str]
    escalated: bool


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    try:
        result = await run_support_pipeline(
            customer_message=req.message,
            customer_id=req.customer_id,
            session_id=req.session_id,
        )
        return ChatResponse(**result)
    except Exception as e:
        log.error("chat_error", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """Server-Sent Events streaming endpoint."""

    async def event_generator():
        session_id = req.session_id or str(uuid.uuid4())
        loop = asyncio.get_event_loop()

        def _sync_stream():
            return list(stream_support_pipeline(
                customer_message=req.message,
                customer_id=req.customer_id,
                session_id=session_id,
            ))

        events = await loop.run_in_executor(None, _sync_stream)
        for event in events:
            yield f"data: {json.dumps(event)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.API_HOST, port=config.API_PORT)
