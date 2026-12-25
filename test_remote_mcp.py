
import requests
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

BASE_URL = "https://twiggy-genie-s5a8.onrender.com"

async def main():
    response = requests.post(
        f"{BASE_URL}/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Hyderabad",
            "budget": 500
        },
        timeout=30
    )
    response.raise_for_status()
    token = response.json()["token"]

    async with streamablehttp_client(
        f"{BASE_URL}/mcp",
        headers={"Authorization": f"Bearer {token}"}
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.list_tools()

            print("REMOTE MCP CONNECTION SUCCESSFUL")
            for tool in result.tools:
                print("-", tool.name)
            print("Total tools:", len(result.tools))

asyncio.run(main())
