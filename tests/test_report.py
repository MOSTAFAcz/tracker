from tracker.report import fmt_duration


def test_fmt_duration():
    assert fmt_duration(5) == "5s"
    assert fmt_duration(65) == "1m 05s"
    assert fmt_duration(3661) == "1h 01m"
