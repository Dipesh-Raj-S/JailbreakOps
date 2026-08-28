"""Abstract base class for LLM providers."""

from abc import ABC, abstractmethod


class LLMProvider(ABC):
    """Interface that every LLM provider must implement.

    Adding a new provider (e.g. OpenAI, Anthropic) means subclassing this
    and implementing ``complete``. The route layer never imports a concrete
    provider directly — it receives one via the factory.
    """

    @abstractmethod
    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int | None = None,
    ) -> str:
        """Send a prompt to the LLM and return the text response.

        Parameters
        ----------
        system_prompt:
            Instructions injected as the system message / system_instruction.
        user_prompt:
            The participant's raw input.
        max_tokens:
            Optional cap on response length (maps to ``max_output_tokens``
            in most provider SDKs). Used for cost control.

        Returns
        -------
        str
            The model's text reply.

        Raises
        ------
        LLMProviderError
            On timeout, HTTP error, or any other provider-level failure.
        """
        ...


class LLMProviderError(Exception):
    """Raised when the LLM provider fails (timeout, API error, etc.)."""

    def __init__(self, message: str, status_code: int = 502):
        self.message = message
        self.status_code = status_code
        super().__init__(message)
