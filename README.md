# AI-Powered Ad Generation Agent

An AI agent service for generating competitor-inspired ad variations, implementing the **MIP-003 standard** for secure payments on the Cardano blockchain.

**Cardano Asia Hackathon - PS-2 (AI Agents on Cardano - Masumi)**

---

## 🔗 Quick Links

| Service | URL | Description |
|---------|-----|-------------|
| **Ad Generation Agent** | https://ads-ai-agent-server-live.up.railway.app/ | AI ad generation service |
| **Payment Service** | https://ads-payment-service-live.up.railway.app/ | Payment processing service |
| **Masumi Admin Dashboard** | https://ads-masumi-payment-live.up.railway.app/admin/ | Payment admin dashboard |
| **Masumi API Docs** | https://ads-masumi-payment-live.up.railway.app/docs/ | Payment API documentation |

---

## 🚀 How It Works - Simple Flow

### Step 1: Register a Job
Create a new ad generation job with your requirements and a unique identifier.

```bash
POST https://ads-payment-service-live.up.railway.app/start_job
{
  "identifier_from_purchaser": "a1b2c3d4e5f6a7b8c9d0e1f2",
  "input_data": {
    "keyword": "AI SaaS",
    "prompt": "AI-powered SaaS platform for startup founders to automate business operations and scale faster",
    "company": "AutoScale AI",
    "target_audience": "startup founders and early-stage entrepreneurs",
    "limit": 2,
    "max_keywords": 3
  }
}
```

**Input Requirements:**
- `identifier_from_purchaser` - Unique hex string (14-26 characters, even length)
- `keyword` - Main keyword for competitor ad discovery
- `prompt` - Detailed description of your product/service
- `company` - Your company name
- `target_audience` - Who your ads target (optional)
- `limit` - Number of competitor ads to analyze (1-5)
- `max_keywords` - Number of keyword variations (1-5)

**What you get back:**
- `job_id` - Track your job status
- `blockchain_identifier` - Used for payment
- Payment details (seller vkey, agent identifier, payment address)

---

### Step 2: Resolve Payment Details
Get payment timing information from Masumi.

```bash
POST https://ads-masumi-payment-live.up.railway.app/api/v1/payment/resolve-blockchain-identifier
Headers:
  token: YOUR_MASUMI_API_KEY
  Content-Type: application/json

Body:
{
  "blockchainIdentifier": "from_step_1",
  "network": "Mainnet",
  "includeHistory": "false"
}
```

**Save these values:**
- `payByTime`
- `submitResultTime`
- `unlockTime`
- `externalDisputeUnlockTime`
- `inputHash`

---

### Step 3: Make Purchase
Pay for the service on the Cardano blockchain using Masumi.

**Important:** You need your own **wallet verification key (vkey)** to make payments.

```bash
POST https://ads-masumi-payment-live.up.railway.app/api/v1/purchase
Headers:
  token: YOUR_MASUMI_API_KEY
  Content-Type: application/json

Body:
{
  "identifierFromPurchaser": "a1b2c3d4e5f6a7b8c9d0e1f2",
  "network": "Mainnet",
  "buyerWalletVkey": "YOUR_WALLET_VKEY_HERE",
  "blockchainIdentifier": "from_step_1",
  "sellerVkey": "from_step_1",
  "agentIdentifier": "from_step_1",
  "payByTime": "from_step_2",
  "submitResultTime": "from_step_2",
  "unlockTime": "from_step_2",
  "externalDisputeUnlockTime": "from_step_2",
  "inputHash": "from_step_2"
}
```

**Cost:** 2 ADA per job (2,000,000 lovelace)

---

### Step 4: Wait for Confirmation
After payment, the blockchain needs ~10 seconds to confirm the transaction.

The agent automatically:
1. Detects your payment on-chain
2. Verifies the amount and recipient
3. Starts processing your ad generation job

---

### Step 5: Poll for Results
Check your job status to get the results.

```bash
GET https://ads-payment-service-live.up.railway.app/status?job_id=YOUR_JOB_ID
```

**Status progression:**
- `pending_payment` → Waiting for payment
- `payment_confirmed` → Payment verified, processing started
- `processing` → AI agent is generating ads
- `completed` → Results ready!
- `failed` → Something went wrong (check error field)

**Polling:** Check every 5-10 seconds until status is `completed`

---

### Step 6: Get Your Results
When status is `completed`, the response includes:

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "payment_confirmed": true,
  "result_submitted": true,
  "result": {
    "pdf_report_url": "https://uukbtxvmzeswebfgacnc.supabase.co/storage/v1/object/public/ad-reports/...",
    "message": "Ad analysis report generated successfully"
  }
}
```

**You get:** A professional PDF report with competitor ad analysis and AI-generated ad variations.

---

## 📋 Complete Example

### Full Payment Flow with AD2-AI

```bash
# 1. CREATE JOB
curl -X POST "https://ads-payment-service-live.up.railway.app/start_job" \
  -H "Content-Type: application/json" \
  -d '{
    "identifier_from_purchaser": "a1b2c3d4e5f6a7b8c9d0e1f2",
    "input_data": {
      "keyword": "AI SaaS",
      "prompt": "AI-powered SaaS platform for startup founders to automate business operations and scale faster",
      "company": "AutoScale AI",
      "target_audience": "startup founders and early-stage entrepreneurs",
      "limit": 2,
      "max_keywords": 3
    }
  }'

# Save the job_id, blockchain_identifier, seller_vkey, agent_identifier from response

# 2. RESOLVE PAYMENT DETAILS
curl -X POST "https://ads-masumi-payment-live.up.railway.app/api/v1/payment/resolve-blockchain-identifier" \
  -H "token: YOUR_MASUMI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "blockchainIdentifier": "FROM_STEP_1",
    "network": "Mainnet",
    "includeHistory": "false"
  }'

# Save: payByTime, submitResultTime, unlockTime, externalDisputeUnlockTime, inputHash

# 3. MAKE PURCHASE
curl -X POST "https://ads-masumi-payment-live.up.railway.app/api/v1/purchase" \
  -H "token: YOUR_MASUMI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "identifierFromPurchaser": "a1b2c3d4e5f6a7b8c9d0e1f2",
    "network": "Mainnet",
    "buyerWalletVkey": "YOUR_WALLET_VKEY",
    "blockchainIdentifier": "FROM_STEP_1",
    "sellerVkey": "FROM_STEP_1",
    "agentIdentifier": "FROM_STEP_1",
    "payByTime": "FROM_STEP_2",
    "submitResultTime": "FROM_STEP_2",
    "unlockTime": "FROM_STEP_2",
    "externalDisputeUnlockTime": "FROM_STEP_2",
    "inputHash": "FROM_STEP_2"
  }'

# 4. WAIT 10 SECONDS FOR BLOCKCHAIN CONFIRMATION
sleep 10

# 5. POLL FOR RESULTS (every 5-10 seconds)
curl "https://ads-payment-service-live.up.railway.app/status?job_id=YOUR_JOB_ID"

# 6. DOWNLOAD PDF REPORT
# When status=completed, use the pdf_report_url from result
```

---

## 🔑 Requirements

### What You Need

1. **Wallet Verification Key (vkey)**
   - Your Cardano wallet's verification key
   - Extract from your wallet using Cardano CLI or wallet software
   - Format: 56-character hexadecimal string
   - **Keep it safe** - needed for all payments

2. **Masumi API Key**
   - Get from Masumi payment service
   - Required for payment API calls
   - Contact Masumi admin for access

3. **Unique Identifier**
   - Generate a random hex string (14-26 characters, even length)
   - Must be unique for each job
   - Example: `openssl rand -hex 10` (generates 20 chars)

4. **2 ADA per Job**
   - Standard price for ad generation service
   - Paid in Cardano (ADA)
   - Settled on Mainnet or Preprod

---

## 🛠️ Technical Architecture

### Components

1. **Ad Generation Agent (ad-server)**
   - Discovers competitor ads from Foreplay
   - Analyzes ad relevance with AI
   - Generates ad variations with Gemini 2.0 Flash
   - Creates professional PDF reports

2. **Payment Service**
   - Handles MIP-003 payment flow
   - Validates transactions on-chain
   - Triggers ad generation after payment
   - Uploads results to Supabase

3. **Masumi Payment Service**
   - Blockchain payment processing
   - Escrow and dispute resolution
   - MIP-003 compliant

---

## 📊 Job Status Flow

```
pending_payment
    ↓
[User makes payment]
    ↓
payment_confirmed
    ↓
processing
    ↓
completed ✅
```

**If something fails:**
```
pending_payment → failed ❌ (payment timeout)
processing → failed ❌ (processing error)
```

**Automatic Refund:**
- If payment is made but job fails, funds are automatically refunded
- MIP-003 escrow protects your payment
- Refund processed on-chain within unlock time
- No manual intervention needed

---

## 🔒 Security & Best Practices

### Do's ✅
- Generate a new unique identifier for each job
- Keep your wallet vkey secure and never share it publicly
- Poll status endpoint every 5-10 seconds (not faster)
- Wait 10 seconds after payment before polling
- Verify the blockchain_identifier before payment

### Don'ts ❌
- Don't reuse identifiers across multiple jobs
- Don't share your Masumi API key
- Don't poll faster than every 5 seconds (rate limiting)
- Don't skip the payment verification step
- Don't use Preprod vkeys on Mainnet (or vice versa)

---

## 📖 Additional Resources

- **MIP-003 Standard:** https://github.com/masumi-network/mips/blob/main/mip-003.md
- **Cardano Documentation:** https://docs.cardano.org/
- **Masumi Payment Protocol:** https://ads-masumi-payment-live.up.railway.app/docs/

---

## 💡 Example Use Cases

### E-commerce Product Launch
```json
{
  "keyword": "organic skincare",
  "prompt": "Premium organic skincare line for sensitive skin",
  "company": "GlowNaturals",
  "target_audience": "women aged 25-40 with sensitive skin",
  "limit": 3,
  "max_keywords": 3
}
```
Get competitor ad analysis and AI-generated variations for your skincare launch.

### SaaS Marketing Campaign
```json
{
  "keyword": "project management software",
  "prompt": "AI-powered project management tool for remote teams",
  "company": "TaskFlow AI",
  "target_audience": "remote team managers and CTOs",
  "limit": 2,
  "max_keywords": 3
}
```
Analyze top-performing SaaS ads and generate optimized variations.

### Local Business Advertising
```json
{
  "keyword": "coffee shop",
  "prompt": "Cozy neighborhood coffee shop with artisan pastries",
  "company": "Bean & Brew",
  "target_audience": "local coffee enthusiasts and remote workers",
  "limit": 2,
  "max_keywords": 2
}
```
Discover what works for local competitors and create compelling ads.

---

## 🐛 Troubleshooting

### Common Issues

**"Job not found"**
- Check your job_id is correct
- Job might have expired (24-hour retention)

**"Payment not confirmed"**
- Wait at least 10 seconds after payment
- Check blockchain explorer for transaction status
- Verify you sent to correct seller address

**"Invalid identifier"**
- Must be hexadecimal (0-9, a-f)
- Length must be 14-26 characters (even length)
- Must be unique per job
- Example valid: `a1b2c3d4e5f6a7b8c9d0` (20 chars)

**"Timeout waiting for results"**
- Jobs can take 5-15 minutes to complete
- Check status endpoint for error messages
- Contact support if stuck in processing

**"Empty PDF / No ads generated"**
- Competitor ads may have been marked as irrelevant
- Try different keywords or broader search terms
- Check if there are active ads in your market

---

## 📞 Support

For issues or questions:
1. Check the API documentation: https://ads-masumi-payment-live.up.railway.app/docs/
2. Review the troubleshooting section
3. Contact Masumi support for payment issues
4. Contact AD2-AI support for ad generation issues

---

## 📄 License

This project implements the MIP-003 standard for decentralized AI agent payments on Cardano.
