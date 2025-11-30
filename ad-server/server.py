#!/usr/bin/env python3
"""
FastAPI Server for ad2.py
Takes user query parameters and runs the script
"""

from fastapi import FastAPI, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, List
import uvicorn
import os
from dotenv import load_dotenv

# Load environment
load_dotenv()

# Import your ad2.py
from ad2 import AdCompetitorAgent

app = FastAPI(title="Ad Generation API")

# =============================================================================
# REQUEST MODEL - Matches ad2.py arguments exactly
# =============================================================================

class AdRequest(BaseModel):
    keyword: str                                    # --keyword
    prompt: str                                     # --prompt
    company: str                                    # --company
    company_logo_url: Optional[str] = None          # --company-logo-url
    limit: int = 10                                 # --limit
    max_keywords: int = 5                           # --max-keywords
    niches: Optional[List[str]] = None              # --niches
    platforms: List[str] = ["facebook", "instagram"] # --platforms
    languages: List[str] = ["en", "english"]        # --languages

# =============================================================================
# IN-MEMORY JOB STORAGE
# =============================================================================

jobs = {}

# =============================================================================
# BACKGROUND PROCESSING
# =============================================================================

def process_ad_generation(job_id: str, request: AdRequest):
    """Run ad2.py with user's parameters"""
    try:
        # Get API keys from .env
        foreplay_key = os.getenv('FOREPLAY_API_KEY')
        gemini_key = os.getenv('GEMINI_API_KEY')
        imagekit_public = os.getenv('IMAGEKIT_PUBLIC_KEY')
        imagekit_private = os.getenv('IMAGEKIT_PRIVATE_KEY')

        if not all([foreplay_key, gemini_key, imagekit_public, imagekit_private]):
            jobs[job_id] = {"status": "failed", "error": "Missing API keys in .env"}
            return

        # Initialize agent (same as your script)
        agent = AdCompetitorAgent(
            foreplay_key,
            gemini_key,
            imagekit_public,
            imagekit_private
        )

        # Create output directory
        output_dir = f"./outputs/{job_id}"
        os.makedirs(output_dir, exist_ok=True)

        # Run workflow with user's parameters (exactly like your CLI)
        output_file = agent.run_workflow(
            keyword=request.keyword,
            user_prompt=request.prompt,
            company_name=request.company,
            company_logo_url=request.company_logo_url,
            niches=request.niches,
            platforms=request.platforms,
            languages=request.languages,
            ad_limit=request.limit,
            output_dir=output_dir,
            max_keywords=request.max_keywords
        )

        # Load results
        import json
        with open(output_file, 'r', encoding='utf-8') as f:
            result = json.load(f)

        # Update job with results
        jobs[job_id] = {
            "status": "completed",
            "result": result,
            "output_file": output_file
        }

    except Exception as e:
        jobs[job_id] = {
            "status": "failed",
            "error": str(e)
        }

# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.post("/generate")
async def generate_ads(request: AdRequest, background_tasks: BackgroundTasks):
    """
    Generate ads - Takes same parameters as CLI

    Example:
    {
      "keyword": "trading course",
      "prompt": "online trading course for beginners",
      "company": "TradeMaster Academy",
      "limit": 10,
      "max_keywords": 5,
      "platforms": ["facebook", "instagram"],
      "languages": ["en", "english"]
    }
    """
    import uuid
    job_id = str(uuid.uuid4())

    # Create job
    jobs[job_id] = {"status": "processing"}

    # Start background processing
    background_tasks.add_task(process_ad_generation, job_id, request)

    return {
        "job_id": job_id,
        "status": "processing",
        "message": f"Generating ads for '{request.keyword}'... Check /status/{job_id}"
    }

@app.get("/status/{job_id}")
async def get_status(job_id: str):
    """Get job status and results"""
    if job_id not in jobs:
        return {"error": "Job not found"}

    return jobs[job_id]

@app.get("/health")
async def health():
    """Health check"""
    return {"status": "healthy", "message": "Ad generation server running"}

@app.get("/")
async def root():
    """API info"""
    return {
        "service": "Ad Generation API",
        "endpoints": {
            "POST /generate": "Start ad generation",
            "GET /status/{job_id}": "Check job status",
            "GET /health": "Health check"
        },
        "example_request": {
            "keyword": "trading course",
            "prompt": "online trading course for beginners",
            "company": "TradeMaster Academy",
            "limit": 10,
            "max_keywords": 5,
            "platforms": ["facebook", "instagram"],
            "languages": ["en", "english"]
        }
    }

# =============================================================================
# RUN SERVER
# =============================================================================

if __name__ == "__main__":
    os.makedirs("outputs", exist_ok=True)
    print("🚀 Ad Generation Server Starting...")
    print("📍 http://localhost:8000")
    print("📖 Docs: http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000)
