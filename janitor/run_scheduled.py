"""Run the janitor pipeline once, headless, for cron or Cloud Scheduler.

Usage (from the project root):

    python -m janitor.run_scheduled                  # standard tier
    JANITOR_DEFERRED=1 python -m janitor.run_scheduled  # deferred tier, 50% off

With JANITOR_DEFERRED=1 every Gemini model turn is queued on the deferred
service tier, so a run can take much longer than in `adk web` (Google targets
completion within 24 hours). Streaming is not supported on that tier, and a
run that is interrupted does not resume.
"""

import asyncio
from pathlib import Path

from dotenv import load_dotenv

# `adk web` loads janitor/.env for us; a plain script has to do it itself,
# before janitor.settings reads the environment.
load_dotenv(Path(__file__).with_name(".env"))

from google.adk.agents import RunConfig  # noqa: E402
from google.adk.models import ServiceTier  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

import janitor.settings as settings  # noqa: E402
from janitor.agent import root_agent  # noqa: E402

APP_NAME = "janitor"
USER_ID = "scheduler"


def build_run_config() -> RunConfig:
    """Deferred tier when JANITOR_DEFERRED=1, otherwise the default tier."""
    if settings.USE_DEFERRED_TIER:
        return RunConfig(service_tier=ServiceTier.DEFERRED)
    return RunConfig()


async def run_once() -> None:
    runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID
    )
    message = types.Content(
        role="user", parts=[types.Part(text="Run the idle VM cleanup.")]
    )
    tier = "deferred" if settings.USE_DEFERRED_TIER else "standard"
    print(f"Running janitor on {settings.GEMINI_MODEL} ({tier} tier)...", flush=True)

    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session.id,
        new_message=message,
        run_config=build_run_config(),
    ):
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    print(f"[{event.author}] {part.text}", flush=True)


if __name__ == "__main__":
    asyncio.run(run_once())
