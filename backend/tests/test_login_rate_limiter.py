import pytest

from app.core.rate_limit import (
    LoginRateLimiter,
    normalise_email,
    too_many_attempts_message,
)

IP = "10.0.0.1"
OTHER_IP = "10.0.0.2"
WINDOW = 900.0


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make(clock: Clock, **overrides: float) -> LoginRateLimiter:
    return LoginRateLimiter(window_seconds=WINDOW, clock=clock, **overrides)  # type: ignore[arg-type]


def fail(limiter: LoginRateLimiter, email: str, ip: str = IP, times: int = 1) -> None:
    for _ in range(times):
        limiter.record_failure(email, ip)


def test_a_fresh_limiter_lets_everyone_try() -> None:
    assert make(Clock()).check("a@example.com", IP) is None


def test_the_fifth_failure_for_the_same_email_and_address_blocks_the_next_try() -> None:
    limiter = make(Clock())
    fail(limiter, "a@example.com", times=4)
    assert limiter.check("a@example.com", IP) is None
    fail(limiter, "a@example.com")
    assert limiter.check("a@example.com", IP) is not None


def test_the_wait_is_worked_out_from_the_failure_that_has_to_age_out() -> None:
    clock = Clock()
    limiter = make(clock)
    for _ in range(5):
        fail(limiter, "a@example.com")
        clock.advance(1)
    clock.advance(-1)
    assert limiter.check("a@example.com", IP) == 896
    clock.advance(100)
    assert limiter.check("a@example.com", IP) == 796


def test_waiting_out_the_block_works_and_one_second_early_does_not() -> None:
    clock = Clock()
    limiter = make(clock)
    for _ in range(5):
        fail(limiter, "a@example.com")
        clock.advance(1)
    clock.advance(-1)
    clock.advance(895)
    assert limiter.check("a@example.com", IP) == 1
    clock.advance(1)
    assert limiter.check("a@example.com", IP) is None


def test_trying_while_blocked_never_makes_the_block_longer() -> None:
    clock = Clock()
    limiter = make(clock)
    fail(limiter, "a@example.com", times=5)
    for _ in range(100):
        assert limiter.check("a@example.com", IP) is not None
    clock.advance(WINDOW)
    assert limiter.check("a@example.com", IP) is None


def test_other_emails_and_other_addresses_are_not_blocked_by_one_pair() -> None:
    limiter = make(Clock())
    fail(limiter, "a@example.com", times=5)
    assert limiter.check("b@example.com", IP) is None
    assert limiter.check("a@example.com", OTHER_IP) is None


def test_one_address_failing_with_many_emails_is_blocked_for_every_email() -> None:
    limiter = make(Clock(), max_per_address=3)
    for index in range(3):
        fail(limiter, f"user{index}@example.com")
    assert limiter.check("someone.new@example.com", IP) is not None
    assert limiter.check("someone.new@example.com", OTHER_IP) is None


def test_one_email_failing_from_many_addresses_is_blocked_from_any_address() -> None:
    limiter = make(Clock(), max_per_email=3)
    for index in range(3):
        fail(limiter, "target@example.com", ip=f"10.0.1.{index}")
    assert limiter.check("target@example.com", "10.0.9.9") is not None
    assert limiter.check("other@example.com", "10.0.9.9") is None


def test_a_correct_password_clears_the_pair_but_not_the_address_count() -> None:
    limiter = make(Clock(), max_per_address=5)
    fail(limiter, "a@example.com", times=4)
    limiter.record_success("a@example.com", IP)
    assert limiter.check("a@example.com", IP) is None
    fail(limiter, "a@example.com")
    assert limiter.check("a@example.com", IP) is not None


def test_a_cleared_pair_gets_a_full_set_of_tries_again() -> None:
    limiter = make(Clock())
    fail(limiter, "a@example.com", times=4)
    limiter.record_success("a@example.com", IP)
    fail(limiter, "a@example.com", times=4)
    assert limiter.check("a@example.com", IP) is None


def test_capitals_and_spaces_in_the_email_make_no_difference() -> None:
    limiter = make(Clock())
    fail(limiter, "  A@Example.COM ", times=5)
    assert limiter.check("a@example.com", IP) is not None
    assert normalise_email("  A@Example.COM ") == "a@example.com"


def test_the_number_of_tracked_keys_is_bounded() -> None:
    limiter = make(Clock(), max_keys=10)
    for index in range(50):
        fail(limiter, f"user{index}@example.com", ip=f"10.2.0.{index}")
    assert limiter.tracked_keys() <= 10


def test_expired_failures_are_forgotten() -> None:
    clock = Clock()
    limiter = make(clock)
    fail(limiter, "a@example.com")
    assert limiter.tracked_keys() == 3
    clock.advance(WINDOW + 1)
    assert limiter.check("a@example.com", IP) is None
    assert limiter.tracked_keys() == 0


def test_reset_forgets_everything() -> None:
    limiter = make(Clock())
    fail(limiter, "a@example.com", times=5)
    limiter.reset()
    assert limiter.check("a@example.com", IP) is None
    assert limiter.tracked_keys() == 0


@pytest.mark.parametrize("name", ["window_seconds", "max_per_pair", "max_per_address", "max_per_email", "max_keys"])
def test_a_limit_below_one_is_refused(name: str) -> None:
    with pytest.raises(ValueError):
        LoginRateLimiter(**{name: 0})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (1, "Too many sign-in attempts. Please try again in 1 minute."),
        (59, "Too many sign-in attempts. Please try again in 1 minute."),
        (61, "Too many sign-in attempts. Please try again in 2 minutes."),
        (900, "Too many sign-in attempts. Please try again in 15 minutes."),
    ],
)
def test_the_message_is_in_whole_minutes_rounded_up(seconds: int, text: str) -> None:
    assert too_many_attempts_message(seconds) == text
