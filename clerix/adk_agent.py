"""Google ADK intent agent. It advises routing, never authorizes a tool call."""
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable

# Load Clerix settings (including disabled tracing) before the frameworks.
from clerix.guardrails import redact
from clerix.intent import Intent

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import Field

logger = logging.getLogger(__name__)


class HelpdeskIntentAgent(BaseAgent):
    """Use a constrained classifier inside ADK's event/session runtime.

    The model is supplied by Clerix (OpenAI when configured), so using ADK
    does not require Gemini credentials or grant it access to the MCP tools.
    """

    classifier: Callable[[str], Awaitable[Intent | None]] = Field(exclude=True)

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        question = "".join(
            part.text or "" for part in (ctx.user_content.parts or [])
        ) if ctx.user_content else ""
        intent = await self.classifier(question)
        # Emit typed JSON rather than executable instructions or tool calls.
        payload = intent.model_dump_json() if intent is not None else "null"
        yield Event(
            author=self.name,
            invocation_id=ctx.invocation_id,
            content=types.Content(role="model", parts=[types.Part(text=payload)]),
        )


async def classify_with_adk(question: str, classifier: Callable[[str], Awaitable[Intent | None]]) -> Intent | None:
    """Run one isolated ADK session over redacted text; discard it after use."""
    try:
        sessions = InMemorySessionService()
        agent = HelpdeskIntentAgent(name="helpdesk_intent", classifier=classifier)
        session = await sessions.create_session(app_name="clerix", user_id="employee")
        message = types.Content(role="user", parts=[types.Part(text=redact(question))])
        intent = None
        runner = Runner(app_name="clerix", agent=agent, session_service=sessions)
        try:
            async for event in runner.run_async(user_id="employee", session_id=session.id, new_message=message):
                if event.author != agent.name or not event.content:
                    continue
                payload = "".join(part.text or "" for part in event.content.parts or [])
                if payload:
                    intent = None if payload == "null" else Intent.model_validate_json(payload)
        finally:
            await runner.close()
        return intent
    except Exception as exc:
        # The LangGraph decision node remains safe even if the ADK runtime or
        # provider fails, because it always rechecks authorization locally.
        logger.warning("ADK classification unavailable (%s); using deterministic routing", type(exc).__name__)
        return None
