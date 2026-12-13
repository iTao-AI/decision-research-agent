"""Langfuse 5.3.0 adapter, imported only by a live privacy session."""
import asyncio

from langfuse import LangfuseGeneration
from langfuse.langchain import CallbackHandler


class ResearchCallback(CallbackHandler):
    """Preserve LangChain callbacks, including cancellation without on_llm_error."""

    # Cancellation cannot interrupt an executor callback between detaching
    # its generation and calling end(). Only the SDK batch worker does I/O.
    run_inline = True

    def _mark_interrupted(self, run_id, error):
        observation = self._runs.get(run_id)
        if isinstance(observation, LangfuseGeneration) and isinstance(
            error, (asyncio.CancelledError, TimeoutError)
        ):
            observation.update(level="ERROR", metadata={
                "stream_cancelled": True, "stream_complete": False,
            })

    def on_llm_error(self, error, *, run_id, **kwargs):
        try:
            self._mark_interrupted(run_id, error)
        finally:
            super().on_llm_error(error, run_id=run_id, **kwargs)

    def close_pending(self, error):
        # langchain-core can cancel agenerate's gather before on_llm_error.
        # The pinned SDK keeps all open runs in insertion order. Descendants
        # must end first; never infer cancellation from exception text.
        for run_id in reversed(tuple(self._runs)):
            try:
                self._mark_interrupted(run_id, error)
            finally:
                observation = self._detach_observation(run_id)
                if observation is not None:
                    try:
                        observation.update(level="ERROR")
                    finally:
                        observation.end()
