import os
import sys

from dotenv import load_dotenv
from elasticsearch import Elasticsearch
from openai import OpenAI

from app.config import ES_HOST

load_dotenv()


def get_es() -> Elasticsearch:
    """Return an Elasticsearch client, or exit with a plain-English error."""
    es = Elasticsearch(ES_HOST)
    try:
        es.info()
    except Exception:
        print(
            f"Error: Cannot connect to Elasticsearch at {ES_HOST}.\n"
            "Make sure Docker is running and you've started Elasticsearch:\n\n"
            "  docker run -d --name elasticsearch -p 9200:9200 \\\n"
            '    -e "discovery.type=single-node" \\\n'
            '    -e "xpack.security.enabled=false" \\\n'
            "    docker.elastic.co/elasticsearch/elasticsearch:8.13.0\n"
        )
        sys.exit(1)
    return es


def get_openai() -> OpenAI:
    """Return an OpenAI client, or exit with a plain-English error."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("Error: OPENAI_API_KEY not set. Copy .env.example to .env and add your key.")
        sys.exit(1)
    return OpenAI(api_key=api_key)
