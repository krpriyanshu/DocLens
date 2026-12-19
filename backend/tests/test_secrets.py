from app.config import Settings, get_settings


def test_api_keys_never_appear_in_reprs_or_errors() -> None:
    settings = Settings(gemini_api_key="sk-test-secret-123", groq_api_key="gsk-test-secret-456")
    for text in (repr(settings), str(settings), str(settings.model_dump())):
        assert "secret-123" not in text and "secret-456" not in text
    assert settings.gemini_api_key.get_secret_value() == "sk-test-secret-123"


def test_tests_do_not_load_real_keys() -> None:
    settings = get_settings()
    assert settings.gemini_api_key.get_secret_value() == ""
    assert settings.groq_api_key.get_secret_value() == ""
