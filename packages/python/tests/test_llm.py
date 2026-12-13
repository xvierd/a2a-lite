"""
Tests for the LLM skill decorators.
"""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from a2a_lite.llm import _extract_user_message, anthropic_skill, bedrock_skill, ollama_skill, openai_skill


class TestExtractUserMessage:
    def test_message_key(self):
        assert _extract_user_message({"message": "hello"}) == "hello"

    def test_text_key(self):
        assert _extract_user_message({"text": "hello"}) == "hello"

    def test_query_key(self):
        assert _extract_user_message({"query": "hello"}) == "hello"

    def test_prompt_key(self):
        assert _extract_user_message({"prompt": "hello"}) == "hello"

    def test_input_key(self):
        assert _extract_user_message({"input": "hello"}) == "hello"

    def test_fallback_first_string(self):
        assert _extract_user_message({"custom_name": "hello"}) == "hello"

    def test_priority_order(self):
        # message should take priority over text
        assert _extract_user_message({"text": "no", "message": "yes"}) == "yes"


class TestOpenAISkill:
    def test_non_streaming_decorator_is_callable(self):
        @openai_skill(model="gpt-4o-mini", system_prompt="You are helpful.")
        async def chat(message: str) -> str: ...

        # Test the wrapper function was created
        assert chat is not None
        assert callable(chat)

        import asyncio

        assert asyncio.iscoroutinefunction(chat)

    @pytest.mark.asyncio
    async def test_openai_import_error(self):
        @openai_skill(model="gpt-4o-mini")
        async def chat(message: str) -> str: ...

        # Should raise ImportError when openai is not installed
        with patch.dict("sys.modules", {"openai": None}):
            with pytest.raises(ImportError, match="openai"):
                await chat(message="hello")

    def test_streaming_decorator_creates_generator(self):
        @openai_skill(model="gpt-4o-mini", streaming=True)
        async def chat(message: str) -> str: ...

        import inspect

        assert inspect.isasyncgenfunction(chat)

    def test_non_streaming_decorator_is_coroutine(self):
        @openai_skill(model="gpt-4o-mini")
        async def chat(message: str) -> str: ...

        import asyncio

        assert asyncio.iscoroutinefunction(chat)


class TestAnthropicSkill:
    @pytest.mark.parametrize("streaming", [False, True])
    @pytest.mark.parametrize("supports_temperature", [False, True])
    @pytest.mark.asyncio
    async def test_temperature_matches_sdk_signature(self, streaming, supports_temperature):
        calls = []

        async def chunks():
            yield "answer"

        @asynccontextmanager
        async def stream():
            yield SimpleNamespace(text_stream=chunks())

        async def create():
            return SimpleNamespace(content=[SimpleNamespace(text="answer")])

        def with_temperature(*, model, system, messages, max_tokens, temperature):
            calls.append(temperature)
            return stream() if streaming else create()

        def without_temperature(*, model, system, messages, max_tokens):
            calls.append(None)
            return stream() if streaming else create()

        method = with_temperature if supports_temperature else without_temperature
        client = SimpleNamespace(messages=SimpleNamespace(stream=method, create=method))

        @anthropic_skill(temperature=0.3, streaming=streaming)
        async def analyze(text: str) -> str: ...

        with patch.dict("sys.modules", {"anthropic": SimpleNamespace(AsyncAnthropic=lambda: client)}):
            result = analyze(text="hello")
            if streaming:
                assert [chunk async for chunk in result] == ["answer"]
            else:
                assert await result == "answer"
        assert calls == [0.3 if supports_temperature else None]

    @pytest.mark.asyncio
    async def test_provider_type_error_is_not_retried(self):
        calls = []

        async def create(**options):
            calls.append(options)
            raise TypeError("provider error")

        client = SimpleNamespace(messages=SimpleNamespace(create=create))
        provider = SimpleNamespace(AsyncAnthropic=lambda: client)

        @anthropic_skill()
        async def analyze(text: str) -> str: ...

        with patch.dict("sys.modules", {"anthropic": provider}), pytest.raises(TypeError, match="provider error"):
            await analyze(text="hello")
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_anthropic_import_error(self):
        @anthropic_skill(model="claude-opus-4-6")
        async def analyze(text: str) -> str: ...

        with patch.dict("sys.modules", {"anthropic": None}):
            with pytest.raises(ImportError, match="anthropic"):
                await analyze(text="hello")

    def test_streaming_decorator_creates_generator(self):
        @anthropic_skill(model="claude-opus-4-6", streaming=True)
        async def analyze(text: str) -> str: ...

        import inspect

        assert inspect.isasyncgenfunction(analyze)

    def test_non_streaming_decorator_is_coroutine(self):
        @anthropic_skill(model="claude-opus-4-6")
        async def analyze(text: str) -> str: ...

        import asyncio

        assert asyncio.iscoroutinefunction(analyze)


class TestOllamaSkill:
    def test_non_streaming_is_coroutine(self):
        @ollama_skill(model="llama3.2")
        async def local(message: str) -> str: ...

        import asyncio

        assert asyncio.iscoroutinefunction(local)

    def test_streaming_is_generator(self):
        @ollama_skill(model="llama3.2", streaming=True)
        async def local(message: str) -> str: ...

        import inspect

        assert inspect.isasyncgenfunction(local)

    @pytest.mark.asyncio
    async def test_non_streaming_calls_httpx(self):
        @ollama_skill(model="llama3.2", base_url="http://localhost:11434")
        async def local(message: str) -> str: ...

        mock_response = MagicMock()
        mock_response.json.return_value = {"message": {"content": "Ollama says hi"}}
        mock_response.raise_for_status = MagicMock()

        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch("httpx.AsyncClient", return_value=mock_client):
            result = await local(message="hello")
            assert result == "Ollama says hi"


class TestBedrockSkill:
    def test_non_streaming_is_coroutine(self):
        @bedrock_skill(model="anthropic.claude-3-haiku-20240307-v1:0")
        async def chat(message: str) -> str: ...

        import asyncio

        assert asyncio.iscoroutinefunction(chat)

    def test_streaming_is_generator(self):
        @bedrock_skill(model="anthropic.claude-3-haiku-20240307-v1:0", streaming=True)
        async def chat(message: str) -> str: ...

        import inspect

        assert inspect.isasyncgenfunction(chat)

    @pytest.mark.asyncio
    async def test_bedrock_import_error(self):
        @bedrock_skill(model="anthropic.claude-3-haiku-20240307-v1:0")
        async def chat(message: str) -> str: ...

        with patch.dict("sys.modules", {"boto3": None}):
            with pytest.raises(ImportError, match="boto3"):
                await chat(message="hello")

    @pytest.mark.asyncio
    async def test_non_streaming_calls_boto3(self):
        @bedrock_skill(
            model="anthropic.claude-3-haiku-20240307-v1:0",
            region_name="us-east-1",
        )
        async def chat(message: str) -> str: ...

        mock_client = MagicMock()
        mock_client.converse.return_value = {
            "output": {
                "message": {
                    "content": [{"text": "Bedrock says hi"}],
                }
            }
        }

        mock_boto3 = MagicMock()
        mock_boto3.client.return_value = mock_client

        with patch.dict("sys.modules", {"boto3": mock_boto3}):
            result = await chat(message="hello")
            assert result == "Bedrock says hi"
            mock_boto3.client.assert_called_once_with("bedrock-runtime", region_name="us-east-1")


class TestDecoratorPreservesMetadata:
    def test_openai_preserves_name(self):
        @openai_skill(model="gpt-4o-mini")
        async def my_chat(message: str) -> str: ...

        assert my_chat.__name__ == "my_chat"

    def test_anthropic_preserves_name(self):
        @anthropic_skill(model="claude-opus-4-6")
        async def my_analyze(text: str) -> str: ...

        assert my_analyze.__name__ == "my_analyze"

    def test_ollama_preserves_name(self):
        @ollama_skill(model="llama3.2")
        async def my_local(message: str) -> str: ...

        assert my_local.__name__ == "my_local"

    def test_bedrock_preserves_name(self):
        @bedrock_skill(model="anthropic.claude-3-haiku-20240307-v1:0")
        async def my_bedrock(message: str) -> str: ...

        assert my_bedrock.__name__ == "my_bedrock"
