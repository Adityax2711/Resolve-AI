"""PostgreSQL-backed LangGraph AsyncPostgresSaver checkpoint management."""

import asyncio
import selectors
import sys
import threading
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.config import get_settings


def to_psycopg_conn_string(database_url: str | None = None) -> str:
    """Convert SQLAlchemy asyncpg URL to standard postgresql:// URI for psycopg."""
    url = database_url or get_settings().database_url
    if url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    elif url.startswith("postgresql+psycopg://"):
        url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)

    parts = urlsplit(url)
    if not parts.query:
        return url
    pairs = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        if k == "ssl":
            pairs.append(("sslmode", "require" if v.lower() in ("true", "require") else v))
        else:
            pairs.append((k, v))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), parts.fragment))


class _SelectorThreadCheckpointProxy(BaseCheckpointSaver[Any]):
    """Run AsyncPostgresSaver on a SelectorEventLoop thread when host loop is ProactorEventLoop."""

    def __init__(self, conn_string: str, *, setup_tables: bool) -> None:
        super().__init__()
        self._conn_string = conn_string
        self._setup_tables = setup_tables
        self._loop = asyncio.SelectorEventLoop(selectors.SelectSelector())
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._saver: AsyncPostgresSaver | None = None
        self._cm: Any = None

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    async def _init_saver(self) -> None:
        self._cm = AsyncPostgresSaver.from_conn_string(self._conn_string)
        self._saver = await self._cm.__aenter__()
        if self._setup_tables:
            await self._saver.setup()

    async def _close_saver(self) -> None:
        if self._cm is not None:
            await self._cm.__aexit__(None, None, None)

    async def start(self) -> None:
        self._thread.start()
        await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(self._init_saver(), self._loop))

    async def close(self) -> None:
        try:
            await asyncio.wrap_future(
                asyncio.run_coroutine_threadsafe(self._close_saver(), self._loop)
            )
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=5.0)
            self._loop.close()

    def _require_saver(self) -> AsyncPostgresSaver:
        if self._saver is None:
            raise RuntimeError("SelectorThreadCheckpointProxy not initialized.")
        return self._saver

    @property
    def config_specs(self) -> Any:
        return self._require_saver().config_specs

    def get_next_version(self, current: str | None, channel: None) -> str:
        return self._require_saver().get_next_version(current, channel)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        saver = self._require_saver()
        return await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(saver.aget_tuple(config), self._loop)
        )

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        saver = self._require_saver()

        async def _collect() -> list[CheckpointTuple]:
            return [
                item
                async for item in saver.alist(config, filter=filter, before=before, limit=limit)
            ]

        items = await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(_collect(), self._loop)
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        saver = self._require_saver()
        return await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(
                saver.aput(config, checkpoint, metadata, new_versions),
                self._loop,
            )
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        saver = self._require_saver()
        await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(
                saver.aput_writes(config, writes, task_id, task_path),
                self._loop,
            )
        )

    async def adelete_thread(self, thread_id: str) -> None:
        saver = self._require_saver()
        await asyncio.wrap_future(
            asyncio.run_coroutine_threadsafe(saver.adelete_thread(thread_id), self._loop)
        )


@asynccontextmanager
async def open_postgres_checkpointer(
    database_url: str | None = None,
    *,
    setup_tables: bool = False,
) -> AsyncIterator[BaseCheckpointSaver[Any]]:
    """Open a PostgreSQL checkpointer compatible with both Selector and Windows Proactor loops."""
    conn_string = to_psycopg_conn_string(database_url)
    if sys.platform == "win32" and isinstance(
        asyncio.get_running_loop(), asyncio.ProactorEventLoop
    ):
        proxy = _SelectorThreadCheckpointProxy(conn_string, setup_tables=setup_tables)
        await proxy.start()
        try:
            yield proxy
        finally:
            await proxy.close()
        return

    async with AsyncPostgresSaver.from_conn_string(conn_string) as checkpointer:
        if setup_tables:
            await checkpointer.setup()
        yield checkpointer
