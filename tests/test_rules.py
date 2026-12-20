from tracker.rules import RuleEngine


def test_rules_categorize_app():
    engine = RuleEngine.load(None)  # loads default if present
    # should not crash
    cat = engine.categorize("firefox", "GitHub - something")
    assert isinstance(cat, str)
    assert cat


def test_rules_custom():
    engine = RuleEngine([
        {"app": "^myapp$", "category": "special"},
        {"app": "firefox", "title": "youtube", "category": "media"},
    ], default_category="other")
    assert engine.categorize("myapp", "") == "special"
    assert engine.categorize("Firefox", "YouTube - Video") == "media"
    assert engine.categorize("Firefox", "Docs") == "other"
