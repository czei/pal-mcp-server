"""Best-effort MCP progress notifications for long-running tools.

The MCP client only receives progress updates when it supplied a `progressToken`
in the request's `_meta` field. When absent, all calls here are no-ops. All
failures are swallowed — progress reporting must never break a tool call.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def report_progress(progress: float, total: float | None = None, message: str | None = None) -> None:
    """Send an MCP progress notification for the current request, if possible.

    Args:
        progress: Current progress value. Must strictly increase across calls
            with the same token (MCP spec).
        total: Optional total units. When provided, clients typically render a
            "X / total" or percentage bar.
        message: Short human-readable status ("Round 1: 2/3 models responded").
    """
    try:
        from mcp.server.lowlevel.server import request_ctx

        ctx = request_ctx.get()
        token = getattr(getattr(ctx, "meta", None), "progressToken", None)
        if token is None:
            return
        await ctx.session.send_progress_notification(
            progress_token=token,
            progress=progress,
            total=total,
            message=message,
        )
    except LookupError:
        # No active request context (e.g. unit test path) — silent no-op.
        return
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("progress notification failed: %s", exc)
