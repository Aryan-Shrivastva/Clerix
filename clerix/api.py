"""HTTP and browser interface; voice transcripts use the exact same ask() path."""
import os
import base64
import hashlib
import hmac
import secrets
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, UploadFile, File, Path, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from clerix.config import ROOT
from clerix.agent import ask
from clerix.retrieval import INDEX
from clerix.mcp_client import call_tool
from clerix.voice import transcribe_audio, synthesize_answer
from clerix.guardrails import redact
from clerix.history import DEMO_EMPLOYEE, save_turn, list_conversations, get_conversation

# A process-local signing key prevents the speech endpoint from synthesizing arbitrary user text.
_SPEECH_KEY = secrets.token_bytes(32)
def speech_token(answer: str) -> str:
    return hmac.new(_SPEECH_KEY, answer.encode("utf-8"), hashlib.sha256).hexdigest()

def with_speech_token(response):
    if os.getenv("OPENAI_API_KEY"):
        return {**response, "speech_token": speech_token(response["answer"])}
    return response

app = FastAPI(title="Clerix",version="1.0.0")
app.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")

class Question(BaseModel):
    question: str = Field(min_length=1,max_length=2000)
    employee_id: Literal["E101","E102","E103"] = "E102"
    channel: Literal["text","voice"] = "text"
    conversation_id: UUID | None = None

class SpeechRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=16384)
    speech_token: str = Field(pattern=r"^[a-f0-9]{64}$")

@app.post("/api/speech")
async def speech(body: SpeechRequest):
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503, "Server voice is not configured.")
    if not hmac.compare_digest(body.speech_token, speech_token(body.answer)):
        raise HTTPException(403, "Only approved Clerix answers may be read aloud.")
    try:
        audio = await synthesize_answer(body.answer)
        if not audio:
            raise ValueError("Empty audio")
    except Exception:
        raise HTTPException(502, "Voice playback unavailable. Try again.")
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control":"no-store"})

@app.get("/")
def home():
    return FileResponse(ROOT/"static"/"index.html")

@app.get("/api/health")
def health():
    return {"status":"ok","database":os.getenv("CLERIX_DB_BACKEND","postgres"),"agent_frameworks":["langgraph","google-adk"],"server_transcription":bool(os.getenv("OPENAI_API_KEY")), "voice_provider":"openai" if os.getenv("OPENAI_API_KEY") else "browser"}

@app.get("/api/policy-index")
def policy_index_status():
    """Report the index used by the running app, not a newly initialized client."""
    try:
        status = INDEX.status()
        if not status["indexed_sections"]:
            raise ValueError("Empty policy index")
        return status
    except Exception:
        raise HTTPException(503, "Policy index is unavailable.")

@app.get("/api/policies/{filename}")
def policy(filename: Literal["hr.md","it.md"]):
    return FileResponse(ROOT/"policies"/filename,media_type="text/plain")

def check_history_owner(conversation_id, employee_id):
    if conversation_id is not None and employee_id != DEMO_EMPLOYEE:
        raise HTTPException(403, "Conversation history is available for Alex's demo account only.")

def persist(conversation_id, employee_id, question, response, channel):
    if conversation_id is None:
        return response
    try:
        save_turn(conversation_id, employee_id, question, response, channel)
        return {**response, "history_saved": True}
    except Exception:
        # A storage failure must not cause a repeated ticket side effect.
        return {**response, "history_saved": False}

@app.get("/api/conversations")
def conversation_list():
    return list_conversations()

@app.get("/api/conversations/{conversation_id}")
def conversation_detail(conversation_id: UUID):
    turns = get_conversation(conversation_id)
    if not turns:
        raise HTTPException(404, "Conversation not found.")
    return {"id": str(conversation_id), "turns": [{**turn, "response": with_speech_token(turn["response"])} for turn in turns]}

@app.post("/api/ask")
async def query(body: Question):
    check_history_owner(body.conversation_id, body.employee_id)
    response = await ask(body.question,body.employee_id)
    return with_speech_token(persist(body.conversation_id, body.employee_id, body.question, response, body.channel))

@app.get("/api/tickets/{ticket_id}")
async def ticket_details(
    ticket_id: str = Path(pattern=r"^CLX-[A-F0-9]{10}$"),
    employee_id: Literal["E101", "E102", "E103"] = "E102",
):
    try:
        data = await call_tool(employee_id, "get_ticket", {"ticket_id": ticket_id})
    except Exception:
        raise HTTPException(503, "Ticket details temporarily unavailable.")
    if "error" in data:
        raise HTTPException(404, "Ticket not found for this demo employee.")
    return data

async def read_voice_transcript(audio: UploadFile):
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(503, "OpenAI voice requires OPENAI_API_KEY; browser voice remains available.")
    data = await audio.read(10*1024*1024+1)
    if not data:
        raise HTTPException(400, "No audio recorded.")
    if len(data)>10*1024*1024:
        raise HTTPException(413, "Audio exceeds 10 MB.")
    try:
        text = await transcribe_audio(data, audio.content_type or "audio/webm")
    except ValueError:
        raise HTTPException(415, "Unsupported audio format.")
    except Exception:
        raise HTTPException(502, "Transcription failed. Try again or use text.")
    if not text or len(text)>2000:
        raise HTTPException(422, "Speak a shorter, clear question.")
    return text

@app.post("/api/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    return {"text": redact(await read_voice_transcript(audio))}

@app.post("/api/voice")
async def voice_exchange(
    audio: UploadFile = File(...),
    employee_id: Literal["E101", "E102", "E103"] = Form("E102"),
    conversation_id: UUID | None = Form(None),
):
    # Send the original transcript through the same guardrails as typed input.
    check_history_owner(conversation_id, employee_id)
    transcript = await read_voice_transcript(audio)
    response = await ask(transcript, employee_id)
    response = persist(conversation_id, employee_id, transcript, response, "voice")
    # Only the already-guarded answer is sent to TTS, never arbitrary user text.
    output = {"transcript": redact(transcript), **with_speech_token(response), "stt_provider":"openai",
              "tts_provider":"unavailable", "audio_base64":None}
    try:
        audio_bytes = await synthesize_answer(response["answer"])
        if audio_bytes:
            output.update(tts_provider="openai", audio_base64=base64.b64encode(audio_bytes).decode("ascii"))
    except Exception:
        # Never rerun the agent or switch to a different voice on TTS failure.
        pass
    return output
