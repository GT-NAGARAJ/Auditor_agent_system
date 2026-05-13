"""Application configuration and constants."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
REPORTS_DIR = BASE_DIR / "reports"

# AWS / Bedrock
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "")

# Audit tuning
MAX_FOLLOW_UPS = 3  # exchanges per control before forced transition
HISTORY_WINDOW = 20  # messages sent to LLM (sliding window)
