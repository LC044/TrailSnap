"""AI inference timeout classification after the lazy openai import refactor.

The openai exception types are now imported on demand, so the classification of
timeout errors must keep working for openai errors, must not change for other
libraries, and must not import openai at all when the error is not an openai
one (the refactor exists to keep cold start cheap).
"""
import sys

import httpx
import pytest
import requests

from app.service import ai_model_state

pytestmark = [pytest.mark.smoke, pytest.mark.module_system]


def _request():
    return httpx.Request("POST", "http://ai.local/v1/chat/completions")


def test_openai_status_error_504_is_reported_as_a_timeout():
    from openai import APIStatusError

    response = httpx.Response(status_code=504, request=_request())
    error = APIStatusError("gateway timeout", response=response, body=None)
    assert ai_model_state.inference_timeout_error(error) == (
        ai_model_state.inference_timeout_message("HTTP 504")
    )


def test_openai_status_error_with_another_status_is_not_a_timeout():
    from openai import APIStatusError

    response = httpx.Response(status_code=500, request=_request())
    error = APIStatusError("server error", response=response, body=None)
    assert ai_model_state.inference_timeout_error(error) is None


def test_openai_timeout_error_is_reported_as_a_timeout():
    from openai import APITimeoutError

    error = APITimeoutError(request=_request())
    assert ai_model_state.inference_timeout_error(error) == (
        ai_model_state.INFERENCE_TIMEOUT_PREFIX
    )


def test_openai_timeout_error_wrapping_a_connect_timeout_is_not_retried():
    from openai import APITimeoutError

    error = APITimeoutError(request=_request())
    error.__cause__ = httpx.ConnectTimeout("connect timed out")
    assert ai_model_state.inference_timeout_error(error) is None


def test_non_openai_errors_are_classified_without_importing_openai(monkeypatch):
    monkeypatch.setitem(sys.modules, "openai", None)
    assert ai_model_state.inference_timeout_error(
        requests.ConnectTimeout("connect timed out")
    ) is None
    assert ai_model_state.inference_timeout_error(
        requests.Timeout("read timed out")
    ) == ai_model_state.INFERENCE_TIMEOUT_PREFIX
