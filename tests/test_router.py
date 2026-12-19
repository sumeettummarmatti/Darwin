"""Router behaviour that matters with real providers (no network here)."""

from pathlib import Path

from core import config
from core.router.router import RoutingConfig, parse_json_object


def test_fenced_or_chatty_json_is_recovered():
    assert parse_json_object('```json\n{"verdict": "CLEAR"}\n```') == {"verdict": "CLEAR"}
    assert parse_json_object('Here you go: {"a": 1} hope it helps') == {"a": 1}


def test_groq_key_selects_the_groq_profile(monkeypatch):
    monkeypatch.delenv("SETU_MODEL_PROFILE", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
    cfg = RoutingConfig(config.CONFIG_DIR / "routing.yaml")
    assert cfg.active_profile == "groq"
    assert cfg.provider(1).model == "openai/gpt-oss-20b" and cfg.provider(2).model == "openai/gpt-oss-120b"


def test_without_a_key_the_simulator_is_used(monkeypatch):
    monkeypatch.delenv("SETU_MODEL_PROFILE", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert RoutingConfig(config.CONFIG_DIR / "routing.yaml").active_profile == "sim"


def test_a_rejected_key_falls_back_to_the_simulator_and_says_so(monkeypatch, kernel):
    from core.router.adapters import OpenAICompatibleAdapter, ProviderAuthError

    def reject(self, system, user, simulate=None):
        raise ProviderAuthError("GROQ_API_KEY was rejected by the provider (401)")

    monkeypatch.setattr(OpenAICompatibleAdapter, "complete", reject)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_expired")
    kernel.routing.set_profile("groq")
    run_id = kernel.orchestrator.start("helpdesk", subject_id="EMP-4821", principal=kernel.principal("USR-4821"),
                                       inputs={"question": "What do I need to bring on day one?"})
    assert kernel.orchestrator.run(run_id)["status"] == "completed"          # the run still finished
    assert kernel.routing.key_status["state"] == "rejected" and kernel.routing.active_profile == "sim"


def test_a_rejected_key_falls_back_to_the_simulator_and_says_so(monkeypatch, kernel):
    from core.router.adapters import OpenAICompatibleAdapter, ProviderAuthError

    def reject(self, system, user, simulate=None):
        raise ProviderAuthError("GROQ_API_KEY was rejected by the provider (401)")

    monkeypatch.setattr(OpenAICompatibleAdapter, "complete", reject)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_expired")
    kernel.routing.set_profile("groq")
    run_id = kernel.orchestrator.start("helpdesk", subject_id="EMP-4821", principal=kernel.principal("USR-4821"),
                                       inputs={"question": "What do I need to bring on day one?"})
    assert kernel.orchestrator.run(run_id)["status"] == "completed"
    assert kernel.routing.key_status["state"] == "rejected" and kernel.routing.active_profile == "sim"


# ── a busy provider must never freeze the platform ────────────────────────────

class _Answer:
    """A provider response, as httpx would hand it over."""
    def __init__(self, status_code, headers=None):
        self.status_code, self.headers, self.text = status_code, headers or {}, ""


def _groq(tier=1):
    from core.router.adapters import OpenAICompatibleAdapter
    return OpenAICompatibleAdapter(RoutingConfig(config.CONFIG_DIR / "routing.yaml").provider(tier))


def test_a_long_rate_limit_is_not_waited_for(monkeypatch):
    import httpx
    import pytest
    from core.router import adapters

    monkeypatch.setenv("SETU_MODEL_PROFILE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
    slept = []
    monkeypatch.setattr(adapters.time, "sleep", slept.append)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Answer(429, {"retry-after": "90"}))
    with pytest.raises(adapters.ProviderBusyError) as busy:
        _groq().complete("s", "{}")
    assert slept == [] and busy.value.retry_after == 90


def test_an_unreachable_provider_counts_as_busy(monkeypatch):
    import httpx
    import pytest
    from core.router import adapters

    monkeypatch.setenv("SETU_MODEL_PROFILE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")

    def timeout(*a, **k):
        raise httpx.ReadTimeout("too slow")

    monkeypatch.setattr(httpx, "post", timeout)
    with pytest.raises(adapters.ProviderBusyError):
        _groq().complete("s", "{}")


def test_a_busy_provider_is_left_alone_until_its_wait_is_over(monkeypatch, kernel):
    from core.router import router as router_module
    from core.router.adapters import OpenAICompatibleAdapter, ProviderBusyError

    asked, now = [], [1000.0]
    monkeypatch.setattr(router_module.time, "monotonic", lambda: now[0])

    def busy(self, system, user, simulate=None):
        asked.append(self.config.model)
        raise ProviderBusyError("provider answered 429", retry_after=60)

    monkeypatch.setattr(OpenAICompatibleAdapter, "complete", busy)
    kernel.routing.set_profile("groq")

    def ask():
        run_id = kernel.orchestrator.start("helpdesk", subject_id="EMP-4821", principal=kernel.principal("USR-4821"),
                                           inputs={"question": "What do I need to bring on day one?"})
        assert kernel.orchestrator.run(run_id)["status"] == "completed"
        return kernel.store.query("SELECT provider, escalation_reason FROM model_calls WHERE run_id = ?", (run_id,))

    ask()
    first = len(asked)
    assert first == len(set(asked))              # each busy model was asked once, never again within the wait
    calls = ask()
    assert len(asked) == first
    assert calls and all(c["provider"] == "sim" and "busy" in c["escalation_reason"] for c in calls)   # and the record says why
    now[0] += 61
    ask()
    assert len(asked) > first                    # once the wait is over the real provider is tried again


def test_loading_the_demo_company_never_calls_a_real_provider(monkeypatch, tmp_path):
    from core.kernel import Kernel
    from core.router.adapters import OpenAICompatibleAdapter
    from tools.seed import seed

    def refuse(self, system, user, simulate=None):
        raise AssertionError("seeding called the real provider")

    monkeypatch.setattr(OpenAICompatibleAdapter, "complete", refuse)
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_MODEL_PROFILE", "groq")
    k = Kernel(tmp_path / "setu.db", tmp_path / "mocks.db")
    seed(k)
    assert {r["provider"] for r in k.store.query("SELECT provider FROM model_calls")} == {"sim"}
    assert k.routing.active_profile == "groq"    # the profile the platform runs on is put back
    k.store.close()
