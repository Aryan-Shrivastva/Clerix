"""monday.com GraphQL adapter. Credentials stay in environment variables."""
import os
import httpx

ENDPOINT = "https://api.monday.com/v2"
MUTATION = """
mutation CreateClerixTicket($boardId: ID!, $name: String!) {
  create_item(board_id: $boardId, item_name: $name) { id }
}
"""

def monday_configured():
    return bool(os.getenv("MONDAY_API_TOKEN", "").strip() and os.getenv("MONDAY_BOARD_ID", "").strip().isdigit())

def create_item(ticket_id, category, description):
    if not monday_configured():
        return {"status": "not_configured"}
    # Send only the redacted issue summary and local correlation ID.
    title = f"[{category}] {ticket_id}: {description}"[:240]
    response = httpx.post(
        ENDPOINT,
        headers={"Authorization": os.environ["MONDAY_API_TOKEN"], "Content-Type": "application/json"},
        json={"query": MUTATION, "variables": {"boardId": os.environ["MONDAY_BOARD_ID"], "name": title}},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("errors"):
        raise RuntimeError("monday.com rejected the request")
    item_id = str(data.get("data", {}).get("create_item", {}).get("id") or "")
    if not item_id.isdigit():
        raise RuntimeError("monday.com did not return an item ID")
    return {"status": "created", "item_id": item_id}
