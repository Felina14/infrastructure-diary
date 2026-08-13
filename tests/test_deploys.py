"""Deploy collection: server-side EventName filtering + novelty seeding."""

import datetime as dt

from diary.collector import deploys


class FakeCloudTrail:
    """Returns one AttachRolePolicy event by actor 'ci-bot'; nothing else."""

    def __init__(self):
        self.queried = []

    def lookup_events(self, **kwargs):
        (attr,) = kwargs["LookupAttributes"]
        name = attr["AttributeValue"]
        self.queried.append(name)
        if name == "AttachRolePolicy":
            return {
                "Events": [
                    {
                        "EventName": "AttachRolePolicy",
                        "Username": "ci-bot",
                        "EventTime": dt.datetime(2026, 8, 7, 12, 47),
                    }
                ]
            }
        return {"Events": []}


def test_filters_server_side_by_event_name():
    ct = FakeCloudTrail()
    deploys.collect_deploy_facts(ct, dt.datetime(2026, 8, 7, 23, 59))
    # one LookupAttributes query per notable event name, not a full-day scan
    assert set(ct.queried) == set(deploys.NOTABLE)


def test_novelty_fires_on_first_sighting_then_stops():
    ct = FakeCloudTrail()
    now = dt.datetime(2026, 8, 7, 23, 59)

    # day 1: actor unseen -> novel
    facts = deploys.collect_deploy_facts(ct, now, known_actors=set())
    fact = next(f for f in facts if "AttachRolePolicy" in f.id)
    assert fact.novel is True
    assert fact.detail["actors"] == ["ci-bot"]

    # day 2: same actor now known -> NOT novel (no more "first time I've seen this")
    facts2 = deploys.collect_deploy_facts(ct, now, known_actors={"ci-bot"})
    fact2 = next(f for f in facts2 if "AttachRolePolicy" in f.id)
    assert fact2.novel is False
