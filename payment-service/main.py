#!/usr/bin/env python3
"""
Ad Generation Service with Masumi Payment Integration
MIP-003 Compliant
"""

import os
import sys
import json
import uuid
import hashlib
import requests
import asyncio
import glob
from datetime import datetime, timedelta
from typing import Optional, Dict
from enum import Enum

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Configuration
PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL", "http://localhost:3001/api/v1")
PAYMENT_API_KEY = os.getenv("PAYMENT_API_KEY")
AGENT_IDENTIFIER = os.getenv("AGENT_IDENTIFIER")
SELLER_VKEY = os.getenv("SELLER_VKEY")
NETWORK = os.getenv("NETWORK", "Preprod")
PAYMENT_AMOUNT = int(os.getenv("PAYMENT_AMOUNT", "2000000"))

# Testing flags
SKIP_PAYMENT_CHECK = os.getenv("SKIP_PAYMENT_CHECK", "false").lower() == "true"

# Ad Server URL
AD_SERVER_URL = os.getenv("AD_SERVER_URL", "http://ad-server:8000")

# Supabase Configuration
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

# Import PDF generator
from pdf_generator import PDFReportGenerator

# Initialize PDF generator
pdf_generator = None
if SUPABASE_URL and SUPABASE_KEY:
    pdf_generator = PDFReportGenerator(SUPABASE_URL, SUPABASE_KEY)

app = FastAPI(title="Ad Generation Service (MIP-003)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# MODELS
# =============================================================================

class JobStatus(str, Enum):
    PENDING_PAYMENT = "pending_payment"
    PAYMENT_CONFIRMED = "payment_confirmed"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

class AdInput(BaseModel):
    keyword: str
    prompt: str
    company: str
    limit: int = 3
    max_keywords: int = 2
    platforms: list = ["facebook", "instagram"]
    languages: list = ["english"]

class StartJobRequest(BaseModel):
    identifier_from_purchaser: str
    input_data: AdInput

class StartJobResponse(BaseModel):
    job_id: str
    status: str
    payment_request: dict

class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    payment_confirmed: bool
    result_submitted: Optional[bool] = None
    result: Optional[dict] = None
    error: Optional[str] = None

# =============================================================================
# JOB STORE
# =============================================================================

jobs = {}

# =============================================================================
# PAYMENT SERVICE
# =============================================================================

def create_payment(agent_id: str, identifier: str, input_data: dict) -> dict:
    """Create payment via Masumi"""
    input_hash = hashlib.sha256(json.dumps(input_data, sort_keys=True).encode()).hexdigest()

    pay_by_time = datetime.now() + timedelta(hours=24)
    submit_result_time = pay_by_time + timedelta(hours=48)

    payload = {
        "agentIdentifier": agent_id,
        "network": NETWORK,
        "inputHash": input_hash,
        "payByTime": pay_by_time.isoformat(),
        "submitResultTime": submit_result_time.isoformat(),
        "identifierFromPurchaser": identifier
    }

    url = f"{PAYMENT_SERVICE_URL}/payment"
    print(f"\n🔵 [CREATE_PAYMENT] Calling Masumi")
    print(f"   URL: {url}")
    print(f"   Payload: {json.dumps(payload, indent=2)}")

    response = requests.post(
        url,
        json=payload,
        headers={"token": PAYMENT_API_KEY, "Content-Type": "application/json"},
        timeout=60
    )

    print(f"   Status Code: {response.status_code}")
    print(f"   Response: {json.dumps(response.json(), indent=2)}")

    response.raise_for_status()
    return response.json()

def check_payment(blockchain_id: str) -> dict:
    """Check if payment is confirmed"""
    payload = {
        "blockchainIdentifier": blockchain_id,
        "network": NETWORK,
        "includeHistory": "false"
    }

    url = f"{PAYMENT_SERVICE_URL}/payment/resolve-blockchain-identifier"
    print(f"\n🟡 [CHECK_PAYMENT] Checking payment status")
    print(f"   URL: {url}")
    print(f"   Blockchain ID: {blockchain_id[:50]}...")

    response = requests.post(
        url,
        json=payload,
        headers={"token": PAYMENT_API_KEY, "Content-Type": "application/json"},
        timeout=60
    )

    result = response.json()
    status = result.get("status")
    next_action = result.get("data", {}).get("NextAction", {}).get("requestedAction", "N/A")
    has_buyer = result.get("data", {}).get("BuyerWallet") is not None

    print(f"   Status Code: {response.status_code}")
    print(f"   Payment Status: {status}")
    print(f"   Next Action: {next_action}")
    print(f"   Has Buyer: {has_buyer}")

    response.raise_for_status()
    return result

def is_payment_confirmed(blockchain_id: str) -> bool:
    """Check payment confirmation"""
    try:
        result = check_payment(blockchain_id)
        if result.get("status") == "success":
            data = result.get("data", {})
            has_buyer = data.get("BuyerWallet") is not None
            has_state = data.get("onChainState") is not None
            next_action = data.get("NextAction", {}).get("requestedAction", "")
            is_locked = next_action in ["FundsLockingRequested", "FundsLocked", "ResultSubmitted", "Completed"]

            is_confirmed = has_buyer or has_state or is_locked
            print(f"   ✓ Payment Confirmed: {is_confirmed}")
            return is_confirmed
        return False
    except Exception as e:
        print(f"   ✗ Payment check failed: {str(e)}")
        return False

def submit_result(blockchain_id: str, result_data: dict) -> dict:
    """Submit result to Masumi"""
    result_hash = hashlib.sha256(json.dumps(result_data, sort_keys=True).encode()).hexdigest()

    payload = {
        "network": NETWORK,
        "blockchainIdentifier": blockchain_id,
        "submitResultHash": result_hash
    }

    url = f"{PAYMENT_SERVICE_URL}/payment/submit-result"
    print(f"\n🟢 [SUBMIT_RESULT] Submitting result to Masumi")
    print(f"   URL: {url}")
    print(f"   Blockchain ID: {blockchain_id[:50]}...")
    print(f"   Result Hash: {result_hash}")
    print(f"   Payload: {json.dumps(payload, indent=2)}")

    response = requests.post(
        url,
        json=payload,
        headers={"token": PAYMENT_API_KEY, "Content-Type": "application/json"},
        timeout=60
    )

    print(f"   Status Code: {response.status_code}")
    print(f"   Response: {json.dumps(response.json(), indent=2)}")

    response.raise_for_status()
    return response.json()

# =============================================================================
# BACKGROUND TASKS
# =============================================================================

async def check_payment_and_process(job_id: str):
    """Check payment and process job"""
    job = jobs.get(job_id)
    if not job:
        return

    blockchain_id = job["blockchain_identifier"]

    # SKIP PAYMENT CHECK for fast testing
    if SKIP_PAYMENT_CHECK:
        print(f"\n🧪 [JOB {job_id[:8]}] SKIP_PAYMENT_CHECK=true - Skipping payment verification")
        print(f"   Processing job immediately for testing...")
        jobs[job_id]["status"] = JobStatus.PAYMENT_CONFIRMED
        jobs[job_id]["payment_confirmed"] = True
        await process_job(job_id)
        return

    print(f"\n⏳ [JOB {job_id[:8]}] Waiting for payment confirmation...")

    # Wait for payment
    for attempt in range(720):  # 1 hour
        if is_payment_confirmed(blockchain_id):
            print(f"\n✅ [JOB {job_id[:8]}] Payment confirmed!")
            jobs[job_id]["status"] = JobStatus.PAYMENT_CONFIRMED
            jobs[job_id]["payment_confirmed"] = True
            await process_job(job_id)
            return

        if attempt % 12 == 0:  # Log every minute
            print(f"   [{attempt//12}m] Still waiting for payment...")

        await asyncio.sleep(5)

    print(f"\n❌ [JOB {job_id[:8]}] Payment timeout after 1 hour")
    jobs[job_id]["status"] = JobStatus.FAILED
    jobs[job_id]["error"] = "Payment timeout"

async def process_job(job_id: str):
    """Process the ad generation job"""
    try:
        job = jobs[job_id]
        jobs[job_id]["status"] = JobStatus.PROCESSING

        input_data = job["input_data"]

        # PREPROD MODE: Use dummy response to save money and time
        if NETWORK == "Preprod":
            print(f"\n🧪 [JOB {job_id[:8]}] PREPROD MODE - Using saved output")
            print(f"   Loading sample response from outputs folder (no actual API calls)")

            # Find the most recent ad_analysis_*.json file (NOT api_logs)
            output_pattern = "../ad-server/outputs/**/ad_analysis_*.json"
            json_files = glob.glob(output_pattern, recursive=True)

            if json_files:
                # Get the most recent file
                latest_file = max(json_files, key=os.path.getmtime)
                print(f"   Using: {os.path.basename(latest_file)}")

                with open(latest_file, 'r', encoding='utf-8') as f:
                    raw_result = json.load(f)

                await asyncio.sleep(2)  # Simulate some processing time
                print(f"\n✅ [JOB {job_id[:8]}] Loaded saved output!")
            else:
                print(f"\n⚠️ No saved outputs found, using minimal dummy data")
                raw_result = {
                    "metadata": {
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "base_keyword": input_data.get("keyword", "sample"),
                        "company_name": input_data.get("company", "TestCompany"),
                        "platforms": input_data.get("platforms", ["facebook"]),
                        "languages": input_data.get("languages", ["english"]),
                        "total_ads_discovered": 0,
                        "total_ads_processed": 0
                    },
                    "ads": []
                }
                await asyncio.sleep(1)

        else:
            # MAINNET/PRODUCTION MODE: Real ad generation
            ad_url = f"{AD_SERVER_URL}/generate"
            print(f"\n🚀 [JOB {job_id[:8]}] Starting ad generation")
            print(f"   URL: {ad_url}")
            print(f"   Input: {json.dumps(input_data, indent=2)}")

            response = requests.post(
                ad_url,
                json=input_data,
                timeout=900  # 15 minutes
            )
            response.raise_for_status()

            server_job_id = response.json()["job_id"]
            print(f"   Ad Server Job ID: {server_job_id}")

            # Poll ad server for results
            print(f"\n🔄 [JOB {job_id[:8]}] Polling ad server for results...")
            for poll_attempt in range(180):
                await asyncio.sleep(5)
                status_resp = requests.get(f"{AD_SERVER_URL}/status/{server_job_id}")
                status = status_resp.json()

                ad_status = status.get("status")
                if poll_attempt % 12 == 0:  # Log every minute
                    print(f"   [{poll_attempt//12}m] Ad generation status: {ad_status}")

                if status.get("status") == "completed":
                    raw_result = status["result"]
                    print(f"\n✅ [JOB {job_id[:8]}] Ad generation completed!")
                    break

                elif status.get("status") == "failed":
                    jobs[job_id]["status"] = JobStatus.FAILED
                    jobs[job_id]["error"] = status.get("error")
                    return
            else:
                jobs[job_id]["status"] = JobStatus.FAILED
                jobs[job_id]["error"] = "Processing timeout"
                return

        # Generate PDF report (REQUIRED) - works for both Preprod and Production
        pdf_url = None
        if pdf_generator:
            try:
                print(f"\n📄 [JOB {job_id[:8]}] Generating PDF report...")
                pdf_url = pdf_generator.generate_and_upload(raw_result, job_id)
                print(f"✅ [JOB {job_id[:8]}] PDF report generated: {pdf_url}")
            except Exception as e:
                print(f"\n❌ [JOB {job_id[:8]}] PDF generation failed: {e}")
                jobs[job_id]["status"] = JobStatus.FAILED
                jobs[job_id]["error"] = f"PDF generation failed: {str(e)}"
                return
        else:
            print(f"⚠️ PDF generator not configured")
            jobs[job_id]["status"] = JobStatus.FAILED
            jobs[job_id]["error"] = "PDF generator not configured"
            return

        # Result is ONLY the PDF URL
        final_result = {
            "pdf_report_url": pdf_url,
            "message": "Ad analysis report generated successfully"
        }

        jobs[job_id]["status"] = JobStatus.COMPLETED
        jobs[job_id]["result"] = final_result

        # Submit result to Masumi (hash the PDF URL)
        try:
            submit_result(job["blockchain_identifier"], final_result)
            jobs[job_id]["result_submitted"] = True
            print(f"✅ Result submitted for {job_id}")
        except Exception as e:
            print(f"⚠️ Failed to submit result: {e}")

    except Exception as e:
        jobs[job_id]["status"] = JobStatus.FAILED
        jobs[job_id]["error"] = str(e)

# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.post("/start_job", response_model=StartJobResponse)
async def start_job(request: StartJobRequest, background_tasks: BackgroundTasks):
    """MIP-003: Start job with payment"""
    if not request.identifier_from_purchaser or len(request.identifier_from_purchaser) < 14:
        raise HTTPException(400, "Invalid identifier_from_purchaser")

    job_id = str(uuid.uuid4())

    print(f"\n{'='*60}")
    print(f"🆕 [START_JOB] New job request")
    print(f"   Job ID: {job_id}")
    print(f"   Identifier: {request.identifier_from_purchaser}")
    print(f"   Input Data: {json.dumps(request.input_data.dict(), indent=2)}")
    print(f"{'='*60}")

    try:
        # Create payment
        payment_response = create_payment(
            AGENT_IDENTIFIER,
            request.identifier_from_purchaser,
            request.input_data.dict()
        )

        if payment_response.get("status") != "success":
            print(f"\n❌ [JOB {job_id[:8]}] Payment creation failed!")
            raise HTTPException(500, "Payment creation failed")

        payment_data = payment_response["data"]
        blockchain_id = payment_data["blockchainIdentifier"]

        print(f"\n✅ [JOB {job_id[:8]}] Payment created successfully")
        print(f"   Blockchain ID: {blockchain_id[:50]}...")

        # Create job
        jobs[job_id] = {
            "job_id": job_id,
            "status": JobStatus.PENDING_PAYMENT,
            "identifier_from_purchaser": request.identifier_from_purchaser,
            "blockchain_identifier": blockchain_id,
            "input_data": request.input_data.dict(),
            "payment_request": payment_data,
            "payment_confirmed": False,
            "result": None,
            "error": None,
            "created_at": datetime.now().isoformat()
        }

        # Start background payment checker
        background_tasks.add_task(check_payment_and_process, job_id)
        print(f"   Background task started: Payment monitoring")

        return StartJobResponse(
            job_id=job_id,
            status=JobStatus.PENDING_PAYMENT,
            payment_request={
                "blockchain_identifier": blockchain_id,
                "payment_address": payment_data["PaymentSource"]["smartContractAddress"],
                "amount": PAYMENT_AMOUNT,
                "seller_vkey": SELLER_VKEY,
                "agent_identifier": AGENT_IDENTIFIER,
                "pay_by_time": payment_data["payByTime"],
                "submit_result_time": payment_data["submitResultTime"]
            }
        )

    except Exception as e:
        raise HTTPException(500, f"Failed to start job: {str(e)}")

@app.get("/status", response_model=JobStatusResponse)
async def get_status(job_id: str):
    """MIP-003: Get job status"""
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"Job {job_id} not found")

    return JobStatusResponse(
        job_id=job["job_id"],
        status=job["status"],
        payment_confirmed=job.get("payment_confirmed", False),
        result_submitted=job.get("result_submitted"),
        result=job.get("result"),
        error=job.get("error")
    )

@app.get("/health")
async def health():
    """Health check"""
    return {"status": "healthy", "network": NETWORK}

@app.get("/")
async def root():
    """API info"""
    return {
        "service": "Ad Generation Service (MIP-003)",
        "network": NETWORK,
        "payment_amount": f"{PAYMENT_AMOUNT / 1_000_000} ADA"
    }

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8002"))
    uvicorn.run(app, host="0.0.0.0", port=port)
