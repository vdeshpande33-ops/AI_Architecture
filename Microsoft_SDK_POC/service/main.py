import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Literal

from agent_framework import Agent
from agent_framework.foundry import FoundryChatClient
from azure.identity import AzureCliCredential
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from service.mock_provider import (
    MockBookingReceipt,
    MockBookingRequest,
    MockShowtime,
    MockShowtimeRequest,
    create_booking_tool,
    create_mock_booking,
    find_mock_showtimes,
    search_showtimes_tool,
)

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2_000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


class ChatResponse(BaseModel):
    reply: str


def create_agent() -> Agent | None:
    endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT")
    if not endpoint:
        return None

    model = os.getenv("FOUNDRY_MODEL", "gpt-4o-mini")
    return Agent(
        client=FoundryChatClient(
            project_endpoint=endpoint,
            model=model,
            credential=AzureCliCredential(),
        ),
        name="MovieBookingDemoAgent",
        tools=[search_showtimes_tool, create_booking_tool],
        instructions=(
            "You are a movie-booking demo agent. Use search_demo_showtimes to search "
            "the fictional demo catalog; never present its results as real listings. "
            "When the user clearly asks to book a chosen demo showtime, use "
            "create_demo_reservation and describe the result as simulated only. "
            "These tools do not issue real tickets or accept payment. Never request "
            "payment details or claim to have booked real cinema tickets."
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.agent = create_agent()
    yield


app = FastAPI(title="Movie Booking Demo Agent API", lifespan=lifespan)


@app.get("/")
async def chat_page() -> FileResponse:
    return FileResponse(PROJECT_ROOT / "web" / "index.html")


@app.get("/assets/chat.js")
async def chat_script() -> FileResponse:
    return FileResponse(PROJECT_ROOT / "dist" / "chat.js")


@app.post("/demo/showtimes", response_model=list[MockShowtime])
async def demo_showtimes(payload: MockShowtimeRequest) -> list[MockShowtime]:
    try:
        return find_mock_showtimes(payload.city, payload.movie, payload.date)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/demo/book", response_model=MockBookingReceipt)
async def demo_book(payload: MockBookingRequest) -> MockBookingReceipt:
    try:
        return create_mock_booking(payload.showtime_id, payload.ticket_count)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
    agent: Agent | None = request.app.state.agent
    if agent is None:
        raise HTTPException(
            status_code=503,
            detail="Configure FOUNDRY_PROJECT_ENDPOINT to enable AI chat.",
        )

    transcript = "\n".join(
        f"{turn.role}: {turn.content}" for turn in payload.history
    )
    prompt = f"{transcript}\nuser: {payload.message}" if transcript else payload.message
    result = await agent.run(prompt)
    return ChatResponse(reply=str(result))
