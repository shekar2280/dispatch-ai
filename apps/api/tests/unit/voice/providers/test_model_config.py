from app.core.config import Settings


def test_default_groq_model_is_supported_replacement():
    assert Settings.model_fields["GROQ_MODEL"].default == "openai/gpt-oss-120b"


def test_explicit_groq_model_is_preserved():
    assert Settings(GROQ_MODEL="openai/gpt-oss-20b").GROQ_MODEL == "openai/gpt-oss-20b"
