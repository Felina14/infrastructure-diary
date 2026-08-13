from diary import fixtures
from diary.config import Config
from diary.salience import scorer


def _select(name, config=None, force=None):
    config = config or Config()
    scored = scorer.score_all(fixtures.build_scenario(name), config)
    return scorer.select(scored, config, force_topics=force or set())


def test_quiet_day_selects_nothing():
    assert _select("quiet") == []


def test_planted_events_all_selected():
    selected = _select("planted")
    topics = {sf.fact.topic for sf in selected}
    assert "deploy:checkout" in topics
    assert "alarm:checkout-5xx" in topics
    assert "cost:NATGateway" in topics
    # the sub-threshold minor metric must NOT be selected
    assert "metric:minor" not in topics


def test_minor_metric_below_threshold():
    config = Config()
    scored = scorer.score_all([fixtures.minor_metric_fact()], config)
    assert scored[0].score < config.select_threshold


def test_scoring_exposes_components():
    config = Config()
    sf = scorer.score_fact(fixtures.alarm_fact(), config)
    assert set(sf.components) == {"baseline", "novelty", "cost", "blast", "kind_prior"}
    assert abs(sf.score - sum(sf.components.values())) < 1e-9


def test_blast_radius_orders_ties():
    config = Config()
    account = fixtures.cost_spike_fact()
    service = fixtures.alarm_fact()
    a = scorer.score_fact(account, config)
    s = scorer.score_fact(service, config)
    # both notable; the account-wide cost spike carries more blast weight
    assert a.components["blast"] > s.components["blast"]


def test_promised_topic_forced_even_when_quiet():
    config = Config()
    scored = scorer.score_all(fixtures.build_scenario("quiet"), config)
    # the minor metric would normally be dropped; force it via a promise
    forced = scorer.select(scored, config, force_topics={"metric:minor"})
    assert {sf.fact.topic for sf in forced} == {"metric:minor"}
