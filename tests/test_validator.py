from dataclasses import dataclass

from diary.narrator import validator


@dataclass
class FakeThread:
    title: str
    topic: str


def test_sourced_numbers_pass():
    allowed = {"812", "240", "3.1"}
    ok, problems = validator.check(
        "The batch hit 812 ms against a 240 baseline.", allowed, [], quiet=False
    )
    assert ok, problems


def test_unsourced_number_fails():
    allowed = {"812", "240"}
    # 1052 was never on the sheet — this is arithmetic-in-prose, forbidden
    ok, problems = validator.check(
        "The batch hit 1052 ms today.", allowed, [], quiet=False
    )
    assert not ok
    assert any("unsourced" in p for p in problems)


def test_thousands_commas_normalized():
    allowed = {"1024"}
    ok, _ = validator.check("It processed 1,024 records.", allowed, [], quiet=False)
    assert ok


def test_promised_thread_must_be_referenced():
    promised = [FakeThread(title="Duration on nightly-batch", topic="metric:batch:duration")]
    # body ignores the promised thread entirely -> loop not closed
    ok, problems = validator.check(
        "Nothing much happened today.", set(), promised, quiet=False
    )
    assert not ok
    assert any("promised thread not closed" in p for p in problems)

    # body references it (>=2 keywords) -> passes the promise gate
    ok, _ = validator.check(
        "The batch duration settled back down.", set(), promised, quiet=False
    )
    assert ok


def test_promise_not_closed_by_incidental_word_collision():
    """Promised the deploy; body mentions only the unrelated checkout-5xx alarm.

    The shared word 'checkout' must NOT count as closing the deploy's loop.
    """
    promised = [
        FakeThread(title="Lambda code deploy to checkout", topic="deploy:checkout")
    ]
    # 'checkout' appears, but only because of the alarm — one keyword, not two.
    ok, problems = validator.check(
        "The checkout-5xx alarm fired 3 times before it settled.",
        {"3"},
        promised,
        quiet=False,
    )
    assert not ok
    assert any("promised thread not closed" in p for p in problems)

    # genuinely referencing the deploy (lambda + deploy + checkout) closes it
    ok, _ = validator.check(
        "The lambda deploy to checkout looks fine now.", set(), promised, quiet=False
    )
    assert ok


def test_quiet_day_brevity_enforced():
    long_body = "A. B. C. D. E."  # five sentences
    ok, problems = validator.check(long_body, set(), [], quiet=True, quiet_max_sentences=2)
    assert not ok
    assert any("quiet day too long" in p for p in problems)

    ok, _ = validator.check("Quiet day. Nothing moved.", set(), [], quiet=True)
    assert ok
