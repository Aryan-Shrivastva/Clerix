"""Optional OpenAI voice provider. Only agent-approved answers are synthesized."""
import os
from openai import AsyncOpenAI

async def transcribe_audio(data: bytes, content_type: str) -> str:
    mime = content_type.partition(";")[0].lower()
    extensions = {"audio/webm":"webm", "audio/ogg":"ogg", "audio/mp4":"mp4", "audio/mpeg":"mp3", "audio/wav":"wav", "audio/x-wav":"wav", "audio/m4a":"m4a", "video/webm":"webm"}
    ext = extensions.get(mime)
    if not ext:
        raise ValueError("Unsupported audio format")
    async with AsyncOpenAI(timeout=30,max_retries=0) as client:
        output = await client.audio.transcriptions.create(
            model=os.getenv("OPENAI_TRANSCRIPTION_MODEL","whisper-1"),
            file=(f"recording.{ext}",data,mime),
        )
    return output.text.strip()

async def synthesize_answer(answer: str) -> bytes:
    async with AsyncOpenAI(timeout=30,max_retries=0) as client:
        response = await client.audio.speech.create(
            model=os.getenv("OPENAI_TTS_MODEL","gpt-4o-mini-tts"),
            voice=os.getenv("OPENAI_TTS_VOICE","alloy"),
            input=answer[:4096],
            response_format="mp3",
        )
        return response.content
