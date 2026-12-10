import os

# Vertex AI retired gemini-2.5-flash on 2026-10-20. gemini-3.8-flash is served
# from the `global` location (set GOOGLE_CLOUD_LOCATION=global); override with
# e.g. GEMINI_MODEL=gemini-3.5-flash-lite for a cheaper model.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

# Run the Gemini agents on the deferred service tier (50% cheaper, queued, no
# streaming). Meant for scheduled runs via `python -m janitor.run_scheduled`,
# not for interactive `adk web` sessions.
USE_DEFERRED_TIER = os.getenv("JANITOR_DEFERRED", "") == "1"

# Where the label-management MCP server is reachable. Default assumes you're
# running `gcloud run services proxy mcp-server --region=us-central1 --port=8081`
# so the proxy handles Cloud Run auth for you. Override via .env if needed.
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8081/")

# A2A cleaner server. Same auth situation as MCP: behind Cloud Run IAM, so
# either run `gcloud run services proxy a2a-server --region=us-central1
# --port=8082` and keep this default, or override with the full public URL
# plus a valid id-token mechanism.
A2A_SERVER_URL = os.getenv("A2A_SERVER_URL", "http://127.0.0.1:8080")

# How far back (in seconds) the monitor looks at CPU/network metrics when
# deciding whether a VM is idle. The lab default is 10 minutes so freshly
# created VMs have data; in a real project use a week or more (604800).
METRICS_LOOKBACK_SECONDS = int(os.getenv("METRICS_LOOKBACK_SECONDS", "600"))

# Gemini Decisions API (gemini-decision-1). Only available through AI Studio
# with an API key for now (no Vertex AI support yet), so this one call uses
# GEMINI_API_KEY while the rest of the app stays on Vertex.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DECISION_MODEL = "gemini-decision-1"
# VMs whose calibrated "is idle" probability is at or above this are passed on
# to the labeler.
IDLE_PROBABILITY_THRESHOLD = float(os.getenv("IDLE_PROBABILITY_THRESHOLD", "0.7"))
