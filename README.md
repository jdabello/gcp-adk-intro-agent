# Cloud Janitor Agent with ADK

This is the companion repository for the [Introduction to Agents with ADK](https://ghacks.dev/hacks/adk-intro) gHack. It includes a basic agent that will be amended with each challenge to build a complete Agentic AI solution for cleaning up idle resources in Google Cloud Projects. The goal of the gHack is to introduce the various ADK concepts in a real-world scenario.

## Getting Started

Install dependencies:

```bash
pip install -r requirements.txt
```

Copy [`janitor/.env.example`](janitor/.env.example) to `janitor/.env` and fill in your GCP project and region:

```bash
cp janitor/.env.example janitor/.env
```

Then edit `janitor/.env` and set `GOOGLE_CLOUD_PROJECT`. Keep `GOOGLE_CLOUD_LOCATION=global`: the agents run on `gemini-3.8-flash`, which Vertex AI serves from `global`, not `us-central1`. Vertex retired the previous default, `gemini-2.5-flash`, on 2026-10-20. To use a different model, set `GEMINI_MODEL`, for example `gemini-3.5-flash-lite`.

Alternatively, generate `janitor/.env` in one shot using your active `gcloud` config:

```bash
cat > janitor/.env <<EOF
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=$(gcloud config get-value project)
GOOGLE_CLOUD_LOCATION=global
EOF
```

### Gemini Decisions API

`resource_monitor_agent` uses the [Gemini Decisions API](https://aistudio.google.com/docs/decisions-api) (`gemini-decision-1`) to decide which VMs are idle. All VM metrics go out in one batched request. For each VM it asks a calibrated yes/no question ("is it idle?") and a Low/Medium/High cleanup-risk score. VMs whose idle probability is at or above `IDLE_PROBABILITY_THRESHOLD` (default `0.7`) are passed to the labeler.

The Decisions API is only available through AI Studio for now, not Vertex AI. Create a key at <https://aistudio.google.com/api-keys> and add it to `janitor/.env`:

```bash
GEMINI_API_KEY=<YOUR_AI_STUDIO_KEY>
```

Only this one call uses the key. VM names and metrics are sent to AI Studio, and every other model call stays on Vertex. The tool uses `client.decisions.create()` from `google-genai` 3.x, with its own client pinned to AI Studio, so it ignores `GOOGLE_GENAI_USE_VERTEXAI`.

### Authentication (only if running outside Cloud Shell)

Cloud Shell is already authenticated. On a local machine, sign in and set the quota project so Vertex AI calls are billed and authorized against your lab project:

```bash
gcloud auth login
gcloud config set project <YOUR_GCP_PROJECT>
gcloud auth application-default login
gcloud auth application-default set-quota-project <YOUR_GCP_PROJECT>
```

### Run the agent

Launch the ADK dev web UI from the project root:

```bash
adk web
```

Then open <http://127.0.0.1:8000> and pick the `janitor` app.

### Scheduled run (deferred tier, 50% off)

For a nightly or weekly cleanup, run the whole pipeline once without the web UI, for example from cron or Cloud Scheduler:

```bash
python -m janitor.run_scheduled                     # standard tier
JANITOR_DEFERRED=1 python -m janitor.run_scheduled  # deferred tier
```

With `JANITOR_DEFERRED=1`, the scanner, monitor and labeler agents use Gemini's [deferred service tier](https://adk.dev/agents/models/google-gemini/deferred-schedule/), which costs 50% less. It went GA for ADK agents on 2026-11-16. The trade-offs:

- Every model turn is queued, so a run can take hours. Google targets completion within 24 hours.
- No streaming, so it doesn't apply to `adk web`, which keeps using the standard tier.
- An interrupted run does not resume.
- Only the Gemini model calls are affected. The A2A cleaner and the Decisions API call run as usual.

If you serve the agent with `adk api_server` instead, send `"service_tier": "deferred"` (and `"streaming": false`) in the `/run` request body.

### Run the tests

The unit tests mock all Google Cloud calls, so they don't need credentials or a project:

```bash
pip install -r requirements-dev.txt
pytest
```

The agent code lives in the [`janitor/`](janitor/) directory. Use [`reset-labels.sh`](reset-labels.sh) to reset resource labels between runs.

## Not yet available

- **Token budgets:** Agent Gateway [token management policies](https://docs.cloud.google.com/gemini-enterprise-agent-platform/govern/policies/token-management-overview) would let you cap the agent's token spend with hourly or daily budgets. Google lists them as "coming soon" (early access only), and they apply only to agents deployed on Cloud Run or GKE, not to `adk web`.
