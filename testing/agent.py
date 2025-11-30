#!/usr/bin/env python3
"""
CrewAI Agent - Structured Query Input
Takes exact parameters like CLI, not natural language
"""

from crewai import Agent, Task, Crew
from crewai.tools import tool
import requests
import time
import json

SERVER_URL = "http://localhost:8000"

@tool("generate_ads")
def generate_ads(query: str) -> str:
    """
    Generate ads from structured query.

    Query format (JSON string):
    {
      "keyword": "trading course",
      "prompt": "online trading course for beginners",
      "company": "TradeMaster Academy",
      "limit": 3,
      "max_keywords": 2,
      "platforms": ["facebook", "instagram"],
      "languages": ["english"]
    }

    Returns:
        JSON with generated ads
    """
    try:
        # Parse the query
        params = json.loads(query)

        # Call API
        response = requests.post(f"{SERVER_URL}/generate", json=params)

        job_id = response.json()["job_id"]
        print(f"✅ Job started: {job_id}")
        print(f"🎯 Keyword: {params['keyword']}")
        print(f"🏢 Company: {params['company']}")
        print(f"🌐 Languages: {params.get('languages', ['english'])}")

        # Poll for results (max 15 minutes)
        for i in range(180):
            time.sleep(5)
            status_resp = requests.get(f"{SERVER_URL}/status/{job_id}")
            status = status_resp.json()

            if status.get("status") == "completed":
                return json.dumps(status["result"], indent=2)

            elif status.get("status") == "failed":
                return f"Error: {status.get('error')}"

            if i % 12 == 0:  # Every 60 seconds
                print(f"⏳ Processing... ({i*5}s)")

        return "Timeout: Job took too long"

    except Exception as e:
        return f"Error: {str(e)}"

# Create agent
agent = Agent(
    role="Ad Generator",
    goal="Generate ads based on structured query parameters",
    backstory="Processes structured ad generation requests",
    tools=[generate_ads],
    verbose=True
)

def run(query_params: dict):
    """
    Run ad generation with structured parameters

    Args:
        query_params: Dict with keyword, prompt, company, etc.
    """
    # Convert dict to JSON string for the tool
    query_json = json.dumps(query_params)

    task = Task(
        description=f"Use the generate_ads tool with this exact query string: {query_json}",
        expected_output="Generated ads JSON",
        agent=agent
    )

    crew = Crew(agents=[agent], tasks=[task], verbose=True)
    result = crew.kickoff()
    return result

if __name__ == "__main__":
    # Quick test - Just ONE query with minimal limits for fast response
    print("🚀 Quick Test - Trading Course")
    print("=" * 60)

    query = {
        "keyword": "trading course",
        "prompt": "online trading course for beginners",
        "company": "TradeMaster Academy",
        "limit": 3,           # Only 3 ads (fast!)
        "max_keywords": 2,    # Only 2 keyword variations (fast!)
        "platforms": ["facebook", "instagram"],
        "languages": ["english"]
    }

    result = run(query)
    print("\n✅ RESULT:")
    print(result)
