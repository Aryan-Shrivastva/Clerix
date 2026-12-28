"""MCP client: launches an isolated stdio server with a fixed demo identity."""
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from clerix.config import ROOT

async def call_tool(actor, name, arguments):
    env = {key: os.environ[key] for key in ('DATABASE_URL', 'CLERIX_DB_BACKEND', 'CLERIX_SQLITE_PATH') if key in os.environ}
    if name == "create_monday_ticket":
        env.update({key: os.environ[key] for key in ("MONDAY_API_TOKEN", "MONDAY_BOARD_ID") if key in os.environ})
    env.update(CLERIX_ACTOR=actor, CLERIX_MCP_CHILD="1", PYTHONUTF8="1")
    params = StdioServerParameters(command=sys.executable,args=["-m","clerix.mcp_server"],env=env,cwd=str(ROOT))
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            result = await session.call_tool(name,arguments)
            if result.isError:
                raise RuntimeError("MCP tool failed")
            if result.structuredContent is not None:
                return result.structuredContent
            return json.loads(result.content[0].text)
