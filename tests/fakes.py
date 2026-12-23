"""Network-free fake chat model for tests."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import Field, PrivateAttr
from qdrant_client import QdrantClient


class FakeChatModel(BaseChatModel):
    """Return scripted replies and record every message list it receives.

    Responses may be plain strings or ``AIMessage`` objects. Tool-call replies
    are written as ``AIMessage(content="", tool_calls=[...])``.
    """

    responses: list[Any] = Field(default_factory=list)
    structured_responses: list[Any] = Field(default_factory=list)
    recorded_messages: list[list[BaseMessage]] = Field(default_factory=list)
    bound_tools: list[Any] = Field(default_factory=list)

    _response_index: int = PrivateAttr(default=0)
    _structured_index: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "quickbasket-scripted-fake-chat-model"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable:
        """Remember the tools and keep the normal LangChain binding behaviour."""
        self.bound_tools = list(tools)
        return self.bind(tools=tools, tool_choice=tool_choice, **kwargs)

    def _next_response(self) -> AIMessage:
        if self._response_index >= len(self.responses):
            raise RuntimeError("The fake chat model has no scripted response left.")
        response = self.responses[self._response_index]
        self._response_index += 1
        if isinstance(response, str):
            return AIMessage(content=response)
        if isinstance(response, AIMessage):
            return response
        raise TypeError("Fake responses must be strings or AIMessage objects.")

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.recorded_messages.append(list(messages))
        generation = ChatGeneration(message=self._next_response())
        return ChatResult(generations=[generation])

    def with_structured_output(
        self,
        schema: Any,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable:
        """Return scripted structured objects without using the network."""

        def _parse(_: Any) -> Any:
            if self._structured_index >= len(self.structured_responses):
                raise RuntimeError(
                    "The fake chat model has no scripted structured response left."
                )
            parsed = self.structured_responses[self._structured_index]
            self._structured_index += 1
            if include_raw:
                return {
                    "raw": AIMessage(content=""),
                    "parsed": parsed,
                    "parsing_error": None,
                }
            return parsed

        return RunnableLambda(_parse)


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic 64-number embeddings for offline tests."""
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """Return an isolated in-memory Qdrant client for offline tests."""
    return QdrantClient(":memory:")
