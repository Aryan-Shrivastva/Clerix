import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if os.getenv('CLERIX_MCP_CHILD') != '1':
    load_dotenv(ROOT / '.env')
os.environ.setdefault('OTEL_SDK_DISABLED', 'true')
os.environ.setdefault('LANGSMITH_TRACING', 'false')

# Fictional, public demo directory; no real employee names or contact details.
EMPLOYEE_NAMES = {"E101": "Alex Morgan", "E102": "Maya Patel", "E103": "Sam Rivera"}
EMPLOYEES = set(EMPLOYEE_NAMES)
