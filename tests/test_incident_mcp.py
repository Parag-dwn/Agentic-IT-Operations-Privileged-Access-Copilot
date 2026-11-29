import pytest
from mcp import Client

from app.mcp.servers.incident_server import mcp


@pytest.mark.anyio
async def test_search_incidents_tool():
    async with Client(mcp) as client:
        result = await client.call_tool("search_incidents", {"query": "VPN"})
        assert result.structured_content is not None


@pytest.mark.anyio
async def test_approval_not_exposed_over_mcp():
    async with Client(mcp) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        assert "search_policies" in tools and "evaluate_access_request" in tools
        assert "approve_access_request" not in tools
