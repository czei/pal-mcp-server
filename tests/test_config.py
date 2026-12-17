"""
Tests for configuration
"""

from config import (
    DEFAULT_MODEL,
    TEMPERATURE_ANALYTICAL,
    TEMPERATURE_BALANCED,
    TEMPERATURE_CREATIVE,
    __author__,
    __updated__,
    __version__,
)


class TestConfig:
    """Test configuration values"""

    def test_version_info(self):
        """Test version information exists and has correct format"""
        # Check version format (e.g., "2.4.1")
        assert isinstance(__version__, str)
        assert len(__version__.split(".")) == 3  # Major.Minor.Patch

        # Check author
        assert __author__ == "Fahad Gilani"

        # Check updated date exists (don't assert on specific format/value)
        assert isinstance(__updated__, str)

    def test_model_config(self):
        """Test model configuration"""
        # DEFAULT_MODEL is set in conftest.py for tests
        assert DEFAULT_MODEL == "gemini-2.5-flash"

    def test_temperature_defaults(self):
        """Test temperature constants"""
        assert TEMPERATURE_ANALYTICAL == 1.0
        assert TEMPERATURE_BALANCED == 1.0
        assert TEMPERATURE_CREATIVE == 1.0


class TestStageReviewConfig:
    """Settings for reviews of Spec Kit documents"""

    def test_defaults_are_valid(self):
        import config

        assert config.STAGE_REVIEW_MODELS[0] == "gpt-6.2-sol"
        assert config.validate_stage_review_config() == []

    def test_limits_must_be_above_zero(self, monkeypatch):
        import config

        for name in (
            "STAGE_REVIEW_TIMEOUT_SECONDS",
            "STAGE_REVIEW_MAX_LOOKUP_ROUNDS",
            "STAGE_REVIEW_MAX_LOOKUPS_PER_ROUND",
            "STAGE_REVIEW_MAX_LOOKUP_TOKENS",
        ):
            with monkeypatch.context() as patched:
                patched.setattr(config, name, 0)
                assert any(name in error for error in config.validate_stage_review_config())
