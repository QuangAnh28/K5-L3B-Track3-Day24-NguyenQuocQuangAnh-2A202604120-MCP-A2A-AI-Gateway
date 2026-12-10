"""Loopback demo host for the sandboxed MCP App and the AG-UI web client."""

from ag_ui.core import RunAgentInput
from mcp import Client
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

from .live import stream
from .review import HERE, URI, build_review

review = build_review()
threads = {}


async def page(request):
    name = "host" if request.url.path == "/" else "live"
    return HTMLResponse((HERE / f"{name}.html").read_text(encoding="utf-8"))


async def resource(request):
    async with Client(review) as client:
        result = await client.read_resource(URI)
        return HTMLResponse(result.contents[0].text)


async def api(request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return JSONResponse({"error": "Expected JSON"}, status_code=415)
    try:
        data = await request.json()
        if request.url.path == "/run":
            spec = RunAgentInput.model_validate(data)
            return StreamingResponse(stream(spec, threads), media_type="text/event-stream")
        name = data["name"]
        if name not in {"list_cases", "review_case", "flag_case", "list_flagged"}:
            raise ValueError("Unknown tool")
        async with Client(review) as client:
            result = await client.call_tool(name, data.get("arguments", {}))
            return JSONResponse(result.model_dump(by_alias=True, exclude_none=True))
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "Invalid request"}, status_code=400)


app = Starlette(
    routes=[
        Route("/", page),
        Route("/live", page),
        Route("/resource", resource),
        Route("/tool", api, methods=["POST"]),
        Route("/run", api, methods=["POST"]),
    ]
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
