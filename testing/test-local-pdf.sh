#!/bin/bash

# Local PDF Generation Test - Complete Payment Flow
# This script automates: Job Creation -> Payment Check -> Purchase -> Status Polling
# Uses: LOCAL payment-service (8002) + LOCAL ad-server (8000) + HOSTED Masumi payment service

set -e  # Exit on error

# Record start time
SCRIPT_START_TIME=$(date +%s)
SCRIPT_START_TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Configuration
# LOCAL services
AGENT_URL="http://localhost:8002"

# HOSTED Masumi payment service (production)
PAYMENT_SERVICE_URL="https://ads-masumi-payment-live.up.railway.app/api/v1"
PAYMENT_API_KEY="masumi-payment-admin-kkjjlowepb7rf4lcqjqkd9dz"
BUYER_WALLET_VKEY="8c3ebc51b07419fbf146e5f3e6bf8aeeba02d96b8b514d08bc5eea12"
NETWORK="Preprod"

# Generate random hex identifier (14-25 chars)
generate_identifier() {
    local length=$((14 + RANDOM % 12))
    openssl rand -hex $(((length + 1) / 2)) | cut -c1-$length
}

print_section() {
    echo -e "\n${BLUE}========================================${NC}"
    echo -e "${BLUE}  $1${NC}"
    echo -e "${BLUE}========================================${NC}"
}

print_elapsed_time() {
    local end_time=$(date +%s)
    local end_timestamp=$(date '+%Y-%m-%d %H:%M:%S')
    local elapsed=$((end_time - SCRIPT_START_TIME))
    local minutes=$((elapsed / 60))
    local seconds=$((elapsed % 60))

    echo -e "\n${BLUE}========================================${NC}"
    echo -e "${BLUE}  ⏱️  EXECUTION TIME${NC}"
    echo -e "${BLUE}========================================${NC}"
    echo -e "${YELLOW}Started:${NC}  $SCRIPT_START_TIMESTAMP"
    echo -e "${YELLOW}Finished:${NC} $end_timestamp"
    echo -e "${YELLOW}Duration:${NC} ${minutes}m ${seconds}s (${elapsed} seconds)"
    echo -e "${BLUE}========================================${NC}"
}

# Display script start
echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}  🚀 LOCAL PDF GENERATION TEST${NC}"
echo -e "${BLUE}========================================${NC}"
echo -e "${YELLOW}Start Time:${NC} $SCRIPT_START_TIMESTAMP"
echo -e "${YELLOW}Local Agent:${NC} $AGENT_URL"
echo -e "${YELLOW}Masumi Payment:${NC} $PAYMENT_SERVICE_URL"
echo -e "${BLUE}========================================${NC}"

# STEP 1: Create Job
print_section "STEP 1: Creating Job"

IDENTIFIER=$(generate_identifier)

echo -e "${YELLOW}📝 Identifier:${NC} $IDENTIFIER"
echo -e "${YELLOW}🎯 Ad Request:${NC} coffee shop (minimal params)"

echo -e "\n${BLUE}🚀 Calling POST $AGENT_URL/start_job${NC}"

CREATE_RESPONSE=$(curl -s -X POST "$AGENT_URL/start_job" \
  -H "Content-Type: application/json" \
  -d "{
    \"identifier_from_purchaser\": \"$IDENTIFIER\",
    \"input_data\": {
      \"keyword\": \"coffee shop\",
      \"prompt\": \"cozy coffee shop downtown\",
      \"company\": \"TestCafe\",
      \"limit\": 1,
      \"max_keywords\": 1
    }
  }")

echo "$CREATE_RESPONSE" | python -m json.tool

# Extract values
JOB_ID=$(echo "$CREATE_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('job_id', ''))")
BLOCKCHAIN_ID=$(echo "$CREATE_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('payment_request', {}).get('blockchain_identifier', ''))")
SELLER_VKEY=$(echo "$CREATE_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('payment_request', {}).get('seller_vkey', ''))")
AGENT_ID=$(echo "$CREATE_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('payment_request', {}).get('agent_identifier', ''))")

if [ -z "$JOB_ID" ] || [ -z "$BLOCKCHAIN_ID" ]; then
    echo -e "${RED}❌ Failed to create job${NC}"
    print_elapsed_time
    exit 1
fi

echo -e "\n${GREEN}✅ Job Created Successfully!${NC}"
echo -e "Job ID: ${YELLOW}$JOB_ID${NC}"
echo -e "Blockchain ID: ${YELLOW}${BLOCKCHAIN_ID:0:50}...${NC}"

sleep 2

# STEP 2: Check Payment Status
print_section "STEP 2: Checking Payment Status"

echo -e "${BLUE}🔍 Calling POST $PAYMENT_SERVICE_URL/payment/resolve-blockchain-identifier${NC}"

PAYMENT_STATUS=$(curl -s -X POST "$PAYMENT_SERVICE_URL/payment/resolve-blockchain-identifier" \
  -H "token: $PAYMENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d "{
    \"blockchainIdentifier\": \"$BLOCKCHAIN_ID\",
    \"network\": \"$NETWORK\",
    \"includeHistory\": \"false\"
  }")

echo "$PAYMENT_STATUS" | python -m json.tool

# Extract payment timing values
PAY_BY_TIME=$(echo "$PAYMENT_STATUS" | python -c "import sys, json; print(json.load(sys.stdin).get('data', {}).get('payByTime', ''))")
SUBMIT_RESULT_TIME=$(echo "$PAYMENT_STATUS" | python -c "import sys, json; print(json.load(sys.stdin).get('data', {}).get('submitResultTime', ''))")
UNLOCK_TIME=$(echo "$PAYMENT_STATUS" | python -c "import sys, json; print(json.load(sys.stdin).get('data', {}).get('unlockTime', ''))")
EXTERNAL_DISPUTE_TIME=$(echo "$PAYMENT_STATUS" | python -c "import sys, json; print(json.load(sys.stdin).get('data', {}).get('externalDisputeUnlockTime', ''))")
INPUT_HASH=$(echo "$PAYMENT_STATUS" | python -c "import sys, json; print(json.load(sys.stdin).get('data', {}).get('inputHash', ''))")

if [ -z "$INPUT_HASH" ]; then
    echo -e "${RED}❌ Failed to get payment status${NC}"
    print_elapsed_time
    exit 1
fi

echo -e "\n${GREEN}✅ Payment Status Retrieved${NC}"

sleep 2

# STEP 3: Make Purchase
print_section "STEP 3: Making Purchase"

echo -e "${BLUE}💳 Calling POST $PAYMENT_SERVICE_URL/purchase${NC}"
echo -e "${YELLOW}Amount: 2 ADA (2,000,000 lovelace)${NC}"

PURCHASE_RESPONSE=$(curl -s -X POST "$PAYMENT_SERVICE_URL/purchase" \
  -H "token: $PAYMENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d "{
    \"identifierFromPurchaser\": \"$IDENTIFIER\",
    \"network\": \"$NETWORK\",
    \"sellerVkey\": \"$SELLER_VKEY\",
    \"agentIdentifier\": \"$AGENT_ID\",
    \"buyerWalletVkey\": \"$BUYER_WALLET_VKEY\",
    \"blockchainIdentifier\": \"$BLOCKCHAIN_ID\",
    \"payByTime\": \"$PAY_BY_TIME\",
    \"submitResultTime\": \"$SUBMIT_RESULT_TIME\",
    \"unlockTime\": \"$UNLOCK_TIME\",
    \"externalDisputeUnlockTime\": \"$EXTERNAL_DISPUTE_TIME\",
    \"inputHash\": \"$INPUT_HASH\"
  }")

echo "$PURCHASE_RESPONSE" | python -m json.tool

PURCHASE_STATUS=$(echo "$PURCHASE_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('status', ''))")

if [ "$PURCHASE_STATUS" != "success" ]; then
    echo -e "${RED}❌ Purchase failed${NC}"
    print_elapsed_time
    exit 1
fi

echo -e "\n${GREEN}✅ Purchase Successful!${NC}"
echo -e "${YELLOW}⏳ Waiting 10 seconds for blockchain confirmation...${NC}"
sleep 10

# STEP 4: Poll Job Status
print_section "STEP 4: Monitoring Job Status"

echo -e "${BLUE}🔄 Polling status for job: $JOB_ID${NC}"
echo -e "${YELLOW}Checking every 5 seconds...${NC}\n"

POLL_COUNT=0
MAX_POLLS=180  # 15 minutes max

while [ $POLL_COUNT -lt $MAX_POLLS ]; do
    STATUS_RESPONSE=$(curl -s "$AGENT_URL/status?job_id=$JOB_ID")

    STATUS=$(echo "$STATUS_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('status', 'unknown'))" 2>/dev/null || echo "error")
    PAYMENT_CONFIRMED=$(echo "$STATUS_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('payment_confirmed', False))" 2>/dev/null || echo "false")
    RESULT_SUBMITTED=$(echo "$STATUS_RESPONSE" | python -c "import sys, json; rs = json.load(sys.stdin).get('result_submitted'); print('N/A' if rs is None else rs)" 2>/dev/null || echo "N/A")
    PDF_URL=$(echo "$STATUS_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('pdf_report_url', ''))" 2>/dev/null || echo "")

    # Print status with emojis
    TIMESTAMP=$(date '+%H:%M:%S')

    case $STATUS in
        "pending_payment")
            STATUS_EMOJI="⏳"
            ;;
        "payment_confirmed")
            STATUS_EMOJI="✅"
            ;;
        "processing")
            STATUS_EMOJI="🔄"
            ;;
        "completed")
            STATUS_EMOJI="✅"
            ;;
        "failed")
            STATUS_EMOJI="❌"
            ;;
        *)
            STATUS_EMOJI="❓"
            ;;
    esac

    PAYMENT_EMOJI="⏳"
    if [ "$PAYMENT_CONFIRMED" = "True" ]; then
        PAYMENT_EMOJI="✅"
    fi

    echo -e "[$TIMESTAMP] $STATUS_EMOJI Status: ${YELLOW}$STATUS${NC} | Payment: $PAYMENT_EMOJI | Result Submitted: $RESULT_SUBMITTED"

    # Check if completed
    if [ "$STATUS" = "completed" ]; then
        echo -e "\n${GREEN}========================================${NC}"
        echo -e "${GREEN}🎉 AD GENERATION COMPLETED!${NC}"
        echo -e "${GREEN}========================================${NC}"

        echo -e "\n${BLUE}📊 Full Response:${NC}\n"
        echo "$STATUS_RESPONSE" | python -m json.tool

        if [ -n "$PDF_URL" ]; then
            echo -e "\n${BLUE}========================================${NC}"
            echo -e "${BLUE}  📄 PDF REPORT${NC}"
            echo -e "${BLUE}========================================${NC}"
            echo -e "${GREEN}$PDF_URL${NC}"
            echo -e "\n${YELLOW}👉 Open this URL in your browser to view the PDF${NC}"
        fi

        print_elapsed_time
        exit 0
    fi

    # Check if failed
    if [ "$STATUS" = "failed" ]; then
        echo -e "\n${RED}========================================${NC}"
        echo -e "${RED}❌ JOB FAILED${NC}"
        echo -e "${RED}========================================${NC}"

        ERROR=$(echo "$STATUS_RESPONSE" | python -c "import sys, json; print(json.load(sys.stdin).get('error', 'Unknown error'))")
        echo -e "${RED}Error: $ERROR${NC}"

        print_elapsed_time
        exit 1
    fi

    sleep 5
    POLL_COUNT=$((POLL_COUNT + 1))
done

echo -e "\n${RED}========================================${NC}"
echo -e "${RED}⏱️  TIMEOUT${NC}"
echo -e "${RED}========================================${NC}"
echo -e "${YELLOW}Job did not complete within $((MAX_POLLS * 5 / 60)) minutes${NC}"
echo -e "${YELLOW}Last status: $STATUS${NC}"
print_elapsed_time
exit 1
