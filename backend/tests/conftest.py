import pytest

from app.deps import get_api_limiter, get_llm_cache, get_llm_limiter


@pytest.fixture(autouse=True)
def _fresh_in_memory_state():
    """Rate-limit counters and the LLM cache are process-wide; isolate every test."""
    for reset in (get_llm_limiter().reset, get_api_limiter().reset, get_llm_cache().clear):
        reset()
    yield
