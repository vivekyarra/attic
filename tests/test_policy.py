from attic import policy
from attic.worker import RescueService


def test_jev_can_only_lower_outcomes():
    assert policy.decide("partial", {"faithful": {"p": 0.99}}, "answered")[0] == "partial"
    assert policy.decide("rescued", {"faithful": {"p": 0.95}, "needs_emulation": {"p": 0.1}}, "answered")[0] == "rescued"
    assert policy.decide("rescued", {"faithful": {"p": 0.6}}, "answered")[0] == "partial"
    assert policy.decide("rescued", {"faithful": {"p": 0.95}, "needs_emulation": {"p": 0.9}}, "answered")[0] == "partial"
    assert policy.decide("rescued", None, "failed")[0] == "partial"


class FlakyJev:
    def __init__(self, status):
        self.status = status

    def verdict(self, *args):
        from attic.clients.jev import JevUnavailable
        raise JevUnavailable("busy", self.status)

    def triage(self, *args):
        return self.verdict()


def test_jev_outage_backs_off_then_never_claims_faithful(tmp_path, monkeypatch):
    service = RescueService(tmp_path)
    monkeypatch.setattr(service, "jev", lambda: FlakyJev(529))
    item_id = "ef" * 16
    service.ledger.enqueue(item_id, "PIE_RECIPE.RTF", "demo", "office-legacy", "x", sample_id="recipe-rtf")
    for _ in range(policy.JEV_MAX_ATTEMPTS + 1):
        service.drain()
        if service.ledger.get(item_id)["state"] != "queued":
            break
    assert service.ledger.get(item_id)["state"] == "partial"
    assert any("retrying" in e["message"] for e in service.ledger.events(item_id))
