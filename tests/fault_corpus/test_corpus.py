"""Devil's Advocate against planted defects. Guards the honest number, in both directions."""

from bench.fault_corpus import run_corpus
from core.devils_advocate import Objection


def test_rules_layer_catches_planted_defects_without_false_alarms(kernel):
    result = run_corpus(kernel)
    assert result["catch_rate_rules"] >= 0.85
    assert result["false_alarm_rate"] == 0
    # Judgement-only defects are exactly what the deterministic layer cannot see.
    assert all(not r["caught_by_rules"] for r in result["rows"] if r["judgement"])


def _noisy_model(kernel, calls):
    """Stands in for a real model that objects to everything, as Groq's tier 1 did on the v1 gate.

    It raises one ungrounded objection in a class the rules decide, and one grounded in the
    first unchecked fact it was shown (if any).
    """
    def factory(run, step, agent):
        def review(plan, budget_left):
            calls.append(run["id"])
            out = [Objection("compensation_coverage", "high", "this might not be reversible", ["payload"], layer="model")]
            for name in plan.get("unchecked_facts") or {}:
                out.append(Objection("reserved_leakage", "high", f"{name} looks wrong", [f"facts.{name}"], layer="model"))
            return out, 0.001
        return review
    return factory


def test_model_runs_only_behind_the_measured_trigger_and_cannot_overrule_rules(kernel, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(kernel, "devils_advocate_model_review", _noisy_model(kernel, calls))
    result = run_corpus(kernel)
    # The trigger fires only where the run carries facts no rule on the step read (F15, F16).
    assert sorted(calls) == ["corpus-F15", "corpus-F16"]
    # A noisy model cannot raise a false alarm on a clean step: it is never asked there,
    # and an objection that does not name an unchecked fact is dropped.
    assert result["false_alarm_rate"] == 0
    rows = {r["id"]: r for r in result["rows"]}
    gate = [e for e in kernel.audit.for_run("corpus-F15") if e["action"] == "devils_advocate.gate_a"][-1]
    detail = gate["detail"]
    assert detail["model_objections_dropped"] == 1 and detail["unchecked_facts"] == ["offer_status"]
    assert all(o["layer"] == "rules" for o in detail["objections"] if o["class"] == "compensation_coverage")
    # A grounded objection is kept and counts as a model catch.
    assert rows["F15"]["caught_by_model"]


def test_rules_only_when_no_trigger_is_declared(kernel, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(kernel, "devils_advocate_model_review", _noisy_model(kernel, calls))
    monkeypatch.delitem(kernel.registry.skills["devils_advocate.review"].raw, "trigger")
    result = run_corpus(kernel)
    assert calls == []
    assert result["model_reviews"] == 0 and result["catch_rate_rules"] >= 0.85
