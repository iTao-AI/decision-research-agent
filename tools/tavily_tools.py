"""Tavily internet search tool with unified retry and timeout handling."""
import asyncio
from contextlib import ExitStack
import os
from threading import RLock
from typing import Literal

from langchain_core.tools import tool
import requests

from agent.research_deployment import PUBLIC_RESEARCH_ENABLED
from agent.source_url_policy import filter_publishable_search_response
from api.context import get_run_context, get_thread_context
from api.monitor import monitor
from tools.retry_utils import TIMEOUTS, retry_async
from tools.cache import cached_tool
from tools.error_projection import classify_exception, projection_for


async def _tavily_search(
    query: str,
    max_results: int,
    topic: str,
    include_raw_content: bool,
    timeout: int,
    include_domains: tuple[str, ...] = (),
) -> dict:
    """Async wrapper around the synchronous Tavily SDK search call.

    Runs the sync TavilyClient.search() in a thread pool executor
    to avoid blocking the event loop, passing the timeout parameter.
    """
    from tavily import TavilyClient

    def search():
        with ExitStack() as stack:
            kwargs = {"api_key": os.getenv("TAVILY_API_KEY")}
            if PUBLIC_RESEARCH_ENABLED:
                session = stack.enter_context(requests.Session())
                session.trust_env = False
                session.max_redirects = 0
                kwargs["session"] = session
            client = TavilyClient(**kwargs)
            return client.search(
                query,
                max_results=max_results,
                include_raw_content=include_raw_content,
                topic=topic,
                timeout=timeout,
                include_domains=include_domains or None,
            )

    result = await asyncio.get_running_loop().run_in_executor(None, search)
    if result is None:
        return []
    return result


# Cache TTL for Tavily: 5 minutes (300s) — balances API cost savings with result freshness
TAVILY_CACHE_TTL = 300


def _project_failure(projection):
    monitor.report_end(
        "tavily_search",
        error=projection.code,
        error_type=projection.error_type,
    )
    return f"[tool_error code={projection.code} error_type={projection.error_type}] {projection.message}"


@cached_tool(ttl=TAVILY_CACHE_TTL, tool_name="tavily_search")
async def _cached_search_with_resilience(
    query: str,
    max_results: int,
    topic: str,
    include_raw_content: bool,
    include_domains: tuple[str, ...] = (),
) -> dict:
    """Resilient Tavily search with centralized retry and timeout, cached."""
    timeout = TIMEOUTS["tavily"]
    # Total timeout accounts for: 3 per-call timeouts + 2 backoff waits (2s + 4s = 6s)
    total_timeout = timeout * 3 + 15  # generous budget including backoff
    response = await asyncio.wait_for(
        retry_async(
            _tavily_search,
            query,
            max_results,
            topic,
            include_raw_content,
            include_domains=include_domains,
            timeout=timeout,
            max_retries=3,
            service_name="tavily",
        ),
        timeout=total_timeout,
    )
    return filter_publishable_search_response(response)


@tool
def internet_search(
    query: str,
    max_results: int = 5,
    topic: Literal["general", "news", "finance"] = "general",
    include_raw_content: bool = False,
):
    """Search the internet for public information, news, or finance data."""
    thread_id = get_run_context() or get_thread_context() or "default"
    result = search_with_dedup(
        query,
        search_fn=_internet_search_impl,
        thread_id=thread_id,
        max_results=max_results,
        topic=topic,
        include_raw_content=include_raw_content,
    )
    return result


def _internet_search_impl(
    query: str,
    max_results: int = 5,
    topic: Literal["general", "news", "finance"] = "general",
    include_raw_content: bool = False,
    include_domains: tuple[str, ...] = (),
):
    """Execute Tavily search without per-thread de-duplication."""
    tool_name = "tavily_search"
    monitor.report_tool(tool_name, {"query": query})
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return _project_failure(
            projection_for(operation="tavily", code="configuration_missing")
        )

    try:
        results = asyncio.run(
            _cached_search_with_resilience(
                query, max_results, topic, include_raw_content, include_domains
            )
        )
        monitor.report_end(tool_name, results)
        return results
    except Exception as e:
        return _project_failure(classify_exception(e, operation="tavily"))


# Per-thread search result cache for de-duplication within a task
_search_cache: dict = {}
_search_cache_lock = RLock()


def _dedup_key(query: str, kwargs: dict) -> tuple:
    return (
        query,
        tuple(sorted((key, repr(value)) for key, value in kwargs.items())),
    )


def search_with_dedup(
    query: str,
    search_fn=None,
    thread_id: str = "default",
    **kwargs,
):
    """Search with deduplication — same query per thread returns cached result.

    Args:
        query: The search query string.
        search_fn: The underlying search function (defaults to internet_search).
        thread_id: Scopes the cache — different threads don't share results.
        **kwargs: Additional arguments passed to the search function.

    Returns:
        Search results (cached or fresh).
    """
    if search_fn is None:
        search_fn = _internet_search_impl

    cache_key = _dedup_key(query, kwargs)
    with _search_cache_lock:
        cache = _search_cache.setdefault(thread_id, {})
        if cache_key in cache:
            monitor.report_cache_hit("tavily_search_dedup", cached=True)
            return cache[cache_key]

    result = search_fn(query, **kwargs)
    with _search_cache_lock:
        _search_cache.setdefault(thread_id, {})[cache_key] = result
    return result


def clear_search_cache(thread_id: str = None):
    """Clear the search cache for a thread, or all threads if None."""
    with _search_cache_lock:
        if thread_id:
            _search_cache.pop(thread_id, None)
        else:
            _search_cache.clear()
