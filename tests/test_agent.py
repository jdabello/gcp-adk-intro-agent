from google.adk.models.google_llm import Gemini

import janitor.agent as agent


def test_build_model_uses_plain_name_on_standard_tier(monkeypatch):
    monkeypatch.setattr(agent.settings, "USE_DEFERRED_TIER", False)
    monkeypatch.setattr(agent.settings, "GEMINI_MODEL", "gemini-3.8-flash")
    assert agent.build_model() == "gemini-3.8-flash"


def test_build_model_enables_interactions_api_on_deferred_tier(monkeypatch):
    monkeypatch.setattr(agent.settings, "USE_DEFERRED_TIER", True)
    monkeypatch.setattr(agent.settings, "GEMINI_MODEL", "gemini-3.8-flash")
    model = agent.build_model()
    assert isinstance(model, Gemini)
    assert model.model == "gemini-3.8-flash"
    assert model.use_interactions_api is True


def test_pipeline_order_is_unchanged():
    assert [a.name for a in agent.root_agent.sub_agents] == [
        "resource_scanner_agent",
        "resource_monitor_agent",
        "resource_labeler_agent",
        "resource_cleaner_agent",
    ]


def test_run_config_follows_deferred_setting(monkeypatch):
    from google.adk.models import ServiceTier

    import janitor.run_scheduled as run_scheduled

    monkeypatch.setattr(run_scheduled.settings, "USE_DEFERRED_TIER", True)
    assert run_scheduled.build_run_config().service_tier == ServiceTier.DEFERRED
    monkeypatch.setattr(run_scheduled.settings, "USE_DEFERRED_TIER", False)
    assert run_scheduled.build_run_config().service_tier is None
