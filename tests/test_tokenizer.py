"""numeric_cores: the one tokenizer shared by sheet-building and draft-checking.

Locks the atomic/unit-aware behavior so a wrong number can't slip through on a
fragment (a time's "14", a stat label's "99", a magnitude that drops its unit).
"""

from diary.models import numeric_cores


def test_clock_time_is_atomic():
    assert numeric_cores("at 14:12") == {"14:12"}
    # a stray "14" must NOT validate against the time's fragment
    assert "14" not in numeric_cores("at 14:12")


def test_currency_and_percent_keep_their_unit():
    assert numeric_cores("$41.30") == {"$41.3"}
    assert numeric_cores("87%") == {"87%"}
    # same magnitude, different quantity — must not collapse
    assert numeric_cores("$41.30").isdisjoint(numeric_cores("41.30"))
    assert numeric_cores("87%").isdisjoint(numeric_cores("87"))


def test_label_led_digits_are_not_measurements():
    assert numeric_cores("p99") == set()
    assert numeric_cores("p99 of 812 ms") == {"812"}
    assert numeric_cores("3-week baseline") == set()  # "3" here is a label, not a value


def test_ordinal_keeps_its_digit_for_streaks():
    assert numeric_cores("3rd Friday") == {"3"}


def test_decimal_and_comma_normalization():
    assert numeric_cores("1,024 records") == {"1024"}
    assert numeric_cores("12.0 vs 12") == {"12"}
    assert numeric_cores("3.10") == {"3.1"}


def test_full_sentence_audit():
    got = numeric_cores("at 14:12, up 87%, $41.30, p99 of 812 ms, 3-week baseline 240 ms")
    assert got == {"14:12", "87%", "$41.3", "812", "240"}


def test_spelled_cardinals_normalize_to_digits():
    assert numeric_cores("making it six in total") == {"6"}
    assert numeric_cores("had nine events") == {"9"}
    assert numeric_cores("four events at 12:50") == {"4", "12:50"}


def test_ordinals_and_word_substrings_do_not_map():
    # ordinals are narrative sequence, not sheet values
    assert numeric_cores("now on its second day") == set()
    assert numeric_cores("its third day") == set()
    # whole-word only: no false hits inside longer words
    assert numeric_cores("tension in the oneshot someone weight") == set()
