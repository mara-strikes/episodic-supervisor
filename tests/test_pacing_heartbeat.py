from pacing.heartbeat import ClaimRegistry

NOW = 1_000_000.0


def test_claim_blocks_second_worker():
    reg = ClaimRegistry()
    assert reg.claim("j1", "w1", NOW, ttl_seconds=60) is not None
    assert reg.claim("j1", "w2", NOW + 10) is None


def test_heartbeat_extends_claim():
    reg = ClaimRegistry()
    reg.claim("j1", "w1", NOW, ttl_seconds=60)
    assert reg.heartbeat("j1", "w1", NOW + 50)
    claim = reg.get("j1")
    assert not claim.is_stale(NOW + 100)
    assert claim.is_stale(NOW + 111)


def test_heartbeat_from_wrong_worker_rejected():
    reg = ClaimRegistry()
    reg.claim("j1", "w1", NOW)
    assert reg.heartbeat("j1", "w2", NOW + 1) is False
    assert reg.heartbeat("missing", "w1", NOW + 1) is False


def test_stale_claim_can_be_reclaimed():
    reg = ClaimRegistry()
    reg.claim("j1", "w1", NOW, ttl_seconds=60)
    assert reg.stale_jobs(NOW + 61) == ["j1"]
    reclaimed = reg.claim("j1", "w2", NOW + 61, ttl_seconds=60)
    assert reclaimed is not None
    assert reclaimed.worker_id == "w2"


def test_release():
    reg = ClaimRegistry()
    reg.claim("j1", "w1", NOW)
    assert reg.release("j1", "w2") is False
    assert reg.release("j1", "w1") is True
    assert reg.get("j1") is None
