"""LLM client factory — abstracts provider details from agent code."""

import boto3
from botocore.config import Config
from langchain_aws import ChatBedrock

from src.utils.config import AWS_REGION, BEDROCK_MODEL_ID

# Shared client with generous timeout for report generation
_boto_config = Config(read_timeout=180, connect_timeout=10, retries={"max_attempts": 3})
_client = boto3.client("bedrock-runtime", region_name=AWS_REGION, config=_boto_config)


def get_llm(temperature=0.3, max_tokens=4096):
    """Return a configured ChatBedrock instance.

    All agents call this — none of them know which provider or model is behind it.
    Swap this one function to change the entire system's LLM.
    """
    return ChatBedrock(
        model_id=BEDROCK_MODEL_ID,
        client=_client,
        model_kwargs={"temperature": temperature, "max_tokens": max_tokens},
    )
