from dataclasses import dataclass

from diary.narrator import validator
from diary.narrator.persona import EXEMPLAR_QUIET, EXEMPLARS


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


def test_spelled_number_is_now_checked():
    """The Aug-12 hole: 'six' is grounded (events=6) and must validate; a wrong
    spelled number ('seven') must be caught just like a wrong digit."""
    sheet = {"6", "23:10"}  # AttachRolePolicy: events 6, at 23:10
    ok, _ = validator.check(
        "It added another event, making it six in total at 23:10.",
        sheet, [], quiet=False,
    )
    assert ok
    ok, problems = validator.check(
        "It added another event, making it seven in total at 23:10.",
        sheet, [], quiet=False,
    )
    assert not ok
    assert any("unsourced" in p for p in problems)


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


def test_parroting_an_exemplar_is_rejected():
    """A copied exemplar asserts facts not on the sheet AND has no numbers to
    catch it — so the shingle gate must reject it structurally."""
    # verbatim copy of the quiet exemplar
    ok, problems = validator.check(
        EXEMPLAR_QUIET, set(), [], quiet=True, exemplars=EXEMPLARS
    )
    assert not ok
    assert any("parrots a persona exemplar" in p for p in problems)

    # the old real-account parrot that started this: 6+ shared words with an
    # exemplar would be caught; a genuinely different quiet line passes
    ok, _ = validator.check(
        "Quiet day. Nothing crossed the bar.", set(), [], quiet=True, exemplars=EXEMPLARS
    )
    assert ok


def test_short_shared_phrases_do_not_trip_the_gate():
    # "I'll keep an eye on it" and other <6-word idioms must remain usable
    ok, _ = validator.check(
        "The deploy landed at 09:00. I'll keep an eye on it.",
        {"09:00"},
        [],
        quiet=False,
        exemplars=EXEMPLARS,
    )
    assert ok


def test_quiet_day_brevity_enforced():
    long_body = "A. B. C. D. E."  # five sentences
    ok, problems = validator.check(long_body, set(), [], quiet=True, quiet_max_sentences=2)
    assert not ok
    assert any("quiet day too long" in p for p in problems)

    ok, _ = validator.check("Quiet day. Nothing moved.", set(), [], quiet=True)
    assert ok
