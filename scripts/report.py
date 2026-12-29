"""Run acceptance prompts; optionally insert actual answers into README."""
import argparse
import asyncio
import os
from pathlib import Path

from clerix.agent import ask
from clerix.cases import CASES
from clerix.config import ROOT

async def main(update=False):
    os.environ.pop("OPENAI_API_KEY",None)
    # Acceptance transcripts exercise the local ticket tool, not a real board.
    os.environ.pop("MONDAY_API_TOKEN",None)
    os.environ.pop("MONDAY_BOARD_ID",None)
    lines = ["| # | Question | Actual answer | Status / source |",
             "|---|---|---|---|"]
    for i,(q,status,expected,section) in enumerate(CASES,1):
        data=await ask(q)
        assert data["status"]==status and expected in data["answer"],(q,data)
        src=", ".join(s["document"]+" / "+s["section"] for s in data["sources"])
        clean=lambda s: s.replace("|","\\|").replace("\n"," ")
        lines.append(f"| {i} | {clean(q)} | {clean(data['answer'])} | {data['status']}"+(f" / {src}" if src else "")+" |")
    backend=os.environ.get("CLERIX_DB_BACKEND","postgres")
    report=f"Recorded from an actual acceptance run using the `{backend}` backend, with LangGraph, Google ADK, Qdrant and real MCP stdio calls. The test actor is E102; the browser demo uses E101. External model and monday.com calls are disabled for reproducibility. Ticket IDs vary per run.\n\n"+"\n".join(lines)
    if update:
        path=ROOT/"README.md"
        text=path.read_text(encoding="utf-8-sig")
        a=text.index("<!-- TRANSCRIPT_START -->")+len("<!-- TRANSCRIPT_START -->")
        b=text.index("<!-- TRANSCRIPT_END -->")
        path.write_text(text[:a]+"\n\n"+report+"\n\n"+text[b:],encoding="utf-8")
    print(report)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--update-readme",action="store_true")
    args=parser.parse_args()
    asyncio.run(main(args.update_readme))
