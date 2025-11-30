#!/usr/bin/env python3
"""
Facebook Ad Competitor Analysis Agent - V4 KEYWORD DISCOVERY + STRICT FILTERS
Keyword Search with Running Duration Filter + Batch Analysis + Relevance Filtering

WORKFLOW:
1. Keyword Discovery - Search ads by keywords with strict filters:
   ✅ Live ads only
   ✅ English language only
   ✅ Image format only
   ✅ Running for 7+ days (proven performers)
   ✅ Sorted by longest_running

2. AI Ranking - Rank all results by relevance to keyword
3. Top Ads Selected - Pick best ads
4. Image Download - Download ALL selected images
5. Relevance Analysis - AI filters irrelevant ads (saves API calls!)
6. Generation - Only generate for relevant ads

STRICT FILTERS ENSURE:
✅ Only proven ads (7+ days running)
✅ Only English ads
✅ Only image format (no videos)
✅ Only active/live ads
"""

import os
import sys
import json
import time
import base64
import requests
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import argparse
import logging
import re
from collections import deque

# Suppress all debug logs from libraries
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

try:
    from google import genai
    from google.genai import types
    from PIL import Image
except ImportError:
    print("Installing required packages...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "google-genai", "pillow", "requests"])
    from google import genai
    from google.genai import types
    from PIL import Image


class RateLimiter:
    """Smart rate limiter for Gemini API"""
    
    def __init__(self, rpm_limit=18, rpd_limit=240):
        self.rpm_limit = rpm_limit
        self.rpd_limit = rpd_limit
        self.request_times = deque()
        self.daily_count = 0
        self.day_start = datetime.now().date()
        
    def wait_if_needed(self):
        """Smart wait to respect rate limits"""
        now = datetime.now()
        current_date = now.date()
        
        if current_date != self.day_start:
            self.daily_count = 0
            self.day_start = current_date
            print("📅 Daily quota reset!")
        
        if self.daily_count >= self.rpd_limit:
            print(f"⚠️  Daily limit reached ({self.rpd_limit} requests).")
            raise Exception(f"Daily rate limit exceeded ({self.rpd_limit} requests)")
        
        one_minute_ago = time.time() - 60
        while self.request_times and self.request_times[0] < one_minute_ago:
            self.request_times.popleft()
        
        if len(self.request_times) >= self.rpm_limit:
            oldest_request = self.request_times[0]
            wait_time = 60 - (time.time() - oldest_request) + 1
            
            if wait_time > 0:
                print(f"  ⏳ Rate limit: Waiting {int(wait_time)}s...")
                time.sleep(wait_time)
                one_minute_ago = time.time() - 60
                while self.request_times and self.request_times[0] < one_minute_ago:
                    self.request_times.popleft()
        
        if self.request_times:
            time_since_last = time.time() - self.request_times[-1]
            if time_since_last < 3:
                wait = 3 - time_since_last
                print(f"  ⏳ Spacing: {wait:.1f}s...")
                time.sleep(wait)
    
    def record_request(self):
        """Record that a request was made"""
        self.request_times.append(time.time())
        self.daily_count += 1
        remaining_today = self.rpd_limit - self.daily_count
        print(f"  📊 Quota: {self.daily_count}/{self.rpd_limit} today ({remaining_today} remaining)")


class AdCompetitorAgent:
    def __init__(self, foreplay_api_key: str, gemini_api_key: str, imagekit_public_key: str, imagekit_private_key: str):
        self.foreplay_api_key = foreplay_api_key
        self.foreplay_base_url = "https://public.api.foreplay.co/api/discovery"
        self.gemini_client = genai.Client(api_key=gemini_api_key)
        self.imagekit_public_key = imagekit_public_key
        self.imagekit_private_key = imagekit_private_key
        self.imagekit_upload_url = "https://upload.imagekit.io/api/v1/files/upload"
        self.results = {"metadata": {}, "ads": []}
        self.image_rate_limiter = RateLimiter(rpm_limit=18, rpd_limit=240)
        self.api_logs = []  # Store raw API requests/responses
        
        print("\n💡 Rate Limit Info:")
        print("   Free Tier: 18 req/min, 240 req/day (Gemini 2.5 Flash Image)")
        print()
    
    def get_ad_details(self, ad_id: str, ad_data: Dict = None) -> Optional[Dict]:
        """
        Get full ad details by ID including image/video URLs
        
        Args:
            ad_id: The unique ad identifier
            ad_data: Original ad data to extract alternate IDs if needed
            
        Returns:
            Complete ad data with media URLs
        """
        # Try multiple possible ID fields
        possible_ids = [ad_id]
        
        if ad_data:
            # Add other possible ID fields
            if ad_data.get('ad_id'):
                possible_ids.append(ad_data['ad_id'])
            if ad_data.get('brand_id'):
                possible_ids.append(ad_data['brand_id'])
        
        headers = {
            "Authorization": f"Bearer {self.foreplay_api_key}",
            "Content-Type": "application/json"
        }
        
        # Try each possible ID
        for try_id in possible_ids:
            url = f"{self.foreplay_base_url}/ads/{try_id}"
            
            try:
                print(f"     🔍 Trying ID: {try_id}")
                response = requests.get(url, headers=headers, timeout=60)
                
                if response.status_code == 200:
                    data = response.json()
                    ad_details = data.get('data', {})
                    print(f"     ✅ Found ad details with ID: {try_id}")
                    return ad_details
                elif response.status_code == 404:
                    continue  # Try next ID
                else:
                    try:
                        error_data = response.json()
                        print(f"     ⚠️  API Error {response.status_code}: {error_data}")
                    except:
                        print(f"     ⚠️  API Error {response.status_code}")
                    
            except Exception as e:
                print(f"     ⚠️  Error with ID {try_id}: {e}")
                continue
        
        # If we get here, none of the IDs worked
        # Return the original ad data if it has image fields
        if ad_data:
            print(f"     ℹ️  Using search result data (no detail endpoint match)")
            return ad_data
        
        return None
    
    def search_brands(self, query: str, limit: int = 10) -> List[Dict]:
        """
        Search for brands by name using Foreplay API
        
        Args:
            query: Brand name search query
            limit: Max results (max 10)
        
        Returns:
            List of brand dictionaries
        """
        print(f"\n🔍 Searching brands: '{query}'...")
        
        url = f"{self.foreplay_base_url}/brands"
        
        headers = {
            "Authorization": f"Bearer {self.foreplay_api_key}",
            "Content-Type": "application/json"
        }
        
        params = {
            "query": query,
            "limit": min(limit, 10)  # API max is 10
        }
        
        try:
            response = requests.get(url, headers=headers, params=params, timeout=60)
            
            # Check for errors and show detailed message
            if response.status_code != 200:
                try:
                    error_data = response.json()
                    print(f"  ❌ API Error {response.status_code}: {error_data}")
                except:
                    print(f"  ❌ API Error {response.status_code}: {response.text[:200]}")
            
            response.raise_for_status()
            
            data = response.json()
            brands = data.get('data', [])
            metadata = data.get('metadata', {})
            
            print(f"  ✅ Found {len(brands)} brands")
            for brand in brands:
                niches = brand.get('niches', [])
                category = brand.get('category', 'N/A')
                print(f"     • {brand.get('name', 'Unknown')} | Category: {category} | Niches: {niches}")
            
            return brands
            
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                print(f"  ⚠️  No brands found for '{query}'")
                return []
            else:
                print(f"  ❌ Brand search failed: {e}")
                raise
        except Exception as e:
            print(f"  ❌ Brand search error: {e}")
            return []
    
    def search_ads_by_brand(
        self,
        brand_id: str,
        brand_name: str,
        display_format: str = "image",
        live_only: bool = True,
        days_back: int = 90,
        limit: int = 20,
        order: str = "longest_running"
    ) -> List[Dict]:
        """
        Search ads for a specific brand ID
        
        Args:
            brand_id: The brand ID from brand search
            brand_name: Brand name for logging
            display_format: Only 'image' format
            live_only: Filter for currently active ads
            days_back: How many days back to search
            limit: Max results per request
            order: Sort order - 'longest_running', 'newest', 'oldest'
        """
        print(f"\n  🎯 Fetching ads for brand: {brand_name}")
        
        url = f"{self.foreplay_base_url}/ads"
        
        headers = {
            "Authorization": f"Bearer {self.foreplay_api_key}",
            "Content-Type": "application/json"
        }
        
        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)
        
        print(f"     📅 Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
        
        # Build query parameters
        query_parts = [
            f"brand_id={brand_id}",
            f"start_date={requests.utils.quote(start_date.strftime('%Y-%m-%d %H:%M:%S'))}",
            f"end_date={requests.utils.quote(end_date.strftime('%Y-%m-%d %H:%M:%S'))}",
            f"display_format={display_format}",
            f"limit={limit}",
            f"order={order}"
        ]
        
        if live_only:
            query_parts.append("live=true")
        
        full_url = f"{url}?{'&'.join(query_parts)}"
        
        try:
            response = requests.get(full_url, headers=headers, timeout=60)
            
            if response.status_code != 200:
                try:
                    error_data = response.json()
                    print(f"     ❌ API Error {response.status_code}: {error_data}")
                except:
                    print(f"     ❌ API Error {response.status_code}: {response.text[:200]}")
            
            response.raise_for_status()
            
            data = response.json()
            ads = data.get('data', [])
            
            print(f"     ✅ Found {len(ads)} ads (sorted by {order})")
            
            return ads
            
        except Exception as e:
            print(f"     ⚠️  Error fetching brand ads: {e}")
            return []
    
    def generate_semantic_keywords(self, base_keyword: str, max_keywords: int = 5) -> List[str]:
        """Generate highly relevant semantic variations of the keyword"""
        print(f"\n🧠 Generating semantic keyword variations for: '{base_keyword}'...")
        
        prompt = f"""Given the keyword: "{base_keyword}"

Generate {max_keywords} HIGHLY RELEVANT search variations that would find the SAME type of ads.

Think about:
1. Direct synonyms (e.g., "attorney" for "lawyer", "divorce attorney" for "divorce lawyer")
2. Related service terms (e.g., "family law", "divorce help")
3. Common search patterns (e.g., "best divorce lawyer", "affordable divorce attorney")
4. Related pain points (e.g., "contested divorce", "quick divorce")
5. Industry-specific terms

IMPORTANT: Only return variations that would find the EXACT SAME type of business/service.

Return ONLY a JSON array of strings (no explanations):
["variation1", "variation2", "variation3"]"""
        
        try:
            response = self.gemini_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            
            keywords = json.loads(response.text)
            # Always include original keyword first
            all_keywords = [base_keyword] + [k for k in keywords if k.lower() != base_keyword.lower()][:max_keywords]
            
            print(f"✅ Generated {len(all_keywords)} search variations:")
            for idx, kw in enumerate(all_keywords, 1):
                print(f"   {idx}. '{kw}'")
            
            return all_keywords
        except Exception as e:
            print(f"⚠️  Keyword generation failed: {e}. Using original only.")
            return [base_keyword]
    
    def search_foreplay_ads(
        self, 
        query: str,
        niches: Optional[List[str]] = None,
        platforms: Optional[List[str]] = None,
        display_format: str = "image",
        live_only: bool = True,
        limit: int = 10,
        order: str = "longest_running",
        languages: Optional[List[str]] = None,
        running_duration_min_days: Optional[int] = None,
        running_duration_max_days: Optional[int] = None
    ) -> List[Dict]:
        """
        Search Foreplay API for ads with comprehensive filters
        
        Args:
            query: Search text for ad name or description
            niches: Filter by industry/category
            platforms: Filter by platform
            display_format: Only 'image' format
            live_only: Filter for currently active ads
            limit: Max results per request (max 250)
            order: Sort order - 'longest_running', 'newest', 'oldest', 'most_relevant'
            languages: Filter by languages (e.g., ['en', 'english'])
            running_duration_min_days: Minimum days ad has been running
            running_duration_max_days: Maximum days ad has been running
        """
        print(f"\n🔍 Searching Foreplay: '{query}'...")
        
        url = f"{self.foreplay_base_url}/ads"
        
        headers = {
            "Authorization": f"Bearer {self.foreplay_api_key}",
            "Content-Type": "application/json"
        }
        
        params = {
            "query": query,
            "limit": limit,
            "order": order
        }
        
        # Don't add display_format, niches, platforms, languages to params dict
        # We'll build the URL manually for proper array formatting
        
        try:
            print(f"  📡 Fetching ads (format: {display_format}, order: {order})...")
            
            # Build URL with proper array parameters
            from urllib.parse import urlencode
            
            # Start with base params
            query_parts = []
            for key, value in params.items():
                query_parts.append(f"{key}={requests.utils.quote(str(value))}")
            
            # Add live filter
            if live_only:
                query_parts.append("live=true")
            
            # Add display_format
            query_parts.append(f"display_format={display_format}")
            
            # Add niches as separate params if provided
            if niches:
                for niche in niches:
                    query_parts.append(f"niches={requests.utils.quote(niche)}")
            
            # Add platforms as separate params if provided
            if platforms:
                for platform in platforms:
                    query_parts.append(f"publisher_platform={platform}")
            
            # Add languages as separate params if provided
            if languages:
                for lang in languages:
                    query_parts.append(f"languages={requests.utils.quote(lang)}")
            
            # Add running duration filters
            if running_duration_min_days is not None:
                query_parts.append(f"running_duration_min_days={running_duration_min_days}")
            
            if running_duration_max_days is not None:
                query_parts.append(f"running_duration_max_days={running_duration_max_days}")
            
            # Build final URL
            full_url = f"{url}?{'&'.join(query_parts)}"
            
            print(f"  🔗 Filters: live={live_only}, format={display_format}, order={order}")
            if running_duration_min_days:
                print(f"  📊 Min running: {running_duration_min_days} days")
            if languages:
                print(f"  🌐 Languages: {languages}")
            
            # Log the raw request
            request_log = {
                "timestamp": datetime.now().isoformat(),
                "method": "GET",
                "url": full_url,
                "headers": {k: v for k, v in headers.items() if k != "Authorization"},
                "query_params": {
                    "query": query,
                    "limit": limit,
                    "order": order,
                    "live": live_only,
                    "display_format": display_format,
                    "niches": niches,
                    "platforms": platforms,
                    "languages": languages,
                    "running_duration_min_days": running_duration_min_days,
                    "running_duration_max_days": running_duration_max_days
                }
            }
            
            response = requests.get(full_url, headers=headers, timeout=60)
            
            # Log the raw response
            response_log = {
                "timestamp": datetime.now().isoformat(),
                "status_code": response.status_code,
                "headers": dict(response.headers),
                "raw_text": response.text[:5000] if len(response.text) > 5000 else response.text  # Limit size
            }
            
            # Store API logs (will be saved with results)
            if not hasattr(self, 'api_logs'):
                self.api_logs = []
            
            self.api_logs.append({
                "request": request_log,
                "response": response_log
            })
            
            # Check for errors and show detailed message
            if response.status_code != 200:
                try:
                    error_data = response.json()
                    print(f"  ❌ API Error {response.status_code}: {error_data}")
                except:
                    print(f"  ❌ API Error {response.status_code}: {response.text[:200]}")
            
            response.raise_for_status()
            
            data = response.json()
            ads = data.get('data', [])
            metadata = data.get('metadata', {})
            
            print(f"  ✅ Found {len(ads)} ads")
            print(f"  📊 Filters applied: {metadata.get('filters', {})}")
            
            return ads
            
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                print(f"  ⚠️  No ads found for '{query}'")
                return []
            elif e.response.status_code == 402:
                print(f"  ❌ Insufficient credits in Foreplay API")
                raise
            else:
                print(f"  ❌ API Error: {e}")
                raise
        except Exception as e:
            print(f"  ❌ Search failed: {e}")
            return []
        """
        Search Foreplay API for ads
        
        Args:
            query: Search text for ad name or description
            niches: Filter by industry/category (e.g., ['fashion', 'beauty'])
            platforms: Filter by platform (e.g., ['facebook', 'instagram'])
            display_format: Only 'image' format (video/carousel excluded)
            live_only: Filter for currently active ads
            days_back: How many days back to search (default 90)
            limit: Max results per request (max 250)
            order: Sort order - 'longest_running', 'newest', 'oldest', 'most_relevant'
        """
        print(f"\n🔍 Searching Foreplay: '{query}'...")
        
        url = f"{self.foreplay_base_url}/ads"
        
        headers = {
            "Authorization": f"Bearer {self.foreplay_api_key}",
            "Content-Type": "application/json"
        }
        
        # Calculate date range (API needs dates in the past)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)
        
        # Debug: print the dates
        print(f"  📅 Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
        
        params = {
            "query": query,
            "start_date": start_date.strftime("%Y-%m-%d %H:%M:%S"),
            "end_date": end_date.strftime("%Y-%m-%d %H:%M:%S"),
            "limit": limit,
            "order": order
        }
        
        # Add optional filters - API expects multiple values as repeated params
        if live_only:
            params["live"] = "true"
        
        # Don't add display_format, niches, or platforms to params dict
        # We'll build the URL manually for proper array formatting
        
        try:
            print(f"  📡 Fetching ads (format: {display_format}, order: {order})...")
            
            # Build URL with proper array parameters
            from urllib.parse import urlencode
            
            # Start with base params
            query_parts = []
            for key, value in params.items():
                query_parts.append(f"{key}={requests.utils.quote(str(value))}")
            
            # Add display_format
            query_parts.append(f"display_format={display_format}")
            
            # Add niches as separate params if provided
            if niches:
                for niche in niches:
                    query_parts.append(f"niches={requests.utils.quote(niche)}")
            
            # Add platforms as separate params if provided
            if platforms:
                for platform in platforms:
                    query_parts.append(f"publisher_platform={platform}")
            
            # Build final URL
            full_url = f"{url}?{'&'.join(query_parts)}"
            
            print(f"  🔗 URL: {full_url[:120]}...")
            
            response = requests.get(full_url, headers=headers, timeout=60)
            
            # Check for errors and show detailed message
            if response.status_code != 200:
                try:
                    error_data = response.json()
                    print(f"  ❌ API Error {response.status_code}: {error_data}")
                except:
                    print(f"  ❌ API Error {response.status_code}: {response.text[:200]}")
            
            response.raise_for_status()
            
            data = response.json()
            ads = data.get('data', [])
            metadata = data.get('metadata', {})
            
            print(f"  ✅ Found {len(ads)} ads")
            print(f"  📊 Filters applied: {metadata.get('filters', {})}")
            
            return ads
            
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                print(f"  ⚠️  No ads found for '{query}'")
                return []
            elif e.response.status_code == 402:
                print(f"  ❌ Insufficient credits in Foreplay API")
                raise
            else:
                print(f"  ❌ API Error: {e}")
                raise
        except Exception as e:
            print(f"  ❌ Search failed: {e}")
            return []
    
    
    def discover_brands_multi_keyword(self, keywords: List[str]) -> List[Dict]:
        """Search for brands across multiple keywords and deduplicate"""
        all_brands = []
        seen_brand_ids = set()
        
        for idx, keyword in enumerate(keywords, 1):
            print(f"\n{'='*60}")
            print(f"Brand Search {idx}/{len(keywords)}: '{keyword}'")
            print(f"{'='*60}")
            
            brands = self.search_brands(keyword, limit=10)
            
            # Deduplicate
            new_brands = 0
            for brand in brands:
                brand_id = brand.get('id')
                if brand_id and brand_id not in seen_brand_ids:
                    seen_brand_ids.add(brand_id)
                    all_brands.append(brand)
                    new_brands += 1
            
            print(f"  ✅ Added {new_brands} unique brands (Total: {len(all_brands)})")
            
            # Small delay between searches
            if idx < len(keywords):
                time.sleep(1)
        
        return all_brands
    
    def search_multiple_keywords(
        self,
        keywords: List[str],
        niches: Optional[List[str]] = None,
        platforms: Optional[List[str]] = None,
        ads_per_keyword: int = 10,
        languages: Optional[List[str]] = None,
        running_duration_min_days: Optional[int] = None
    ) -> List[Dict]:
        """Search ads across multiple keywords with deduplication"""
        all_ads = []
        seen_ad_ids = set()
        
        for idx, keyword in enumerate(keywords, 1):
            print(f"\n{'='*60}")
            print(f"Keyword {idx}/{len(keywords)}: '{keyword}'")
            print(f"{'='*60}")
            
            # Search with longest_running first to get proven winners
            ads = self.search_foreplay_ads(
                query=keyword,
                niches=niches,
                platforms=platforms,
                display_format="image",
                live_only=True,
                limit=ads_per_keyword,
                order="longest_running",
                languages=languages,
                running_duration_min_days=running_duration_min_days
            )
            
            # Deduplicate
            new_ads = 0
            for ad in ads:
                ad_id = ad.get('id')
                if ad_id and ad_id not in seen_ad_ids:
                    seen_ad_ids.add(ad_id)
                    all_ads.append(ad)
                    new_ads += 1
            
            print(f"✅ Added {new_ads} unique ads (Total: {len(all_ads)})")
            
            # Small delay between keywords
            if idx < len(keywords):
                time.sleep(1)
        
        return all_ads
    
    def rank_ads_by_relevance(self, ads: List[Dict], keyword: str, max_ads: int = 20) -> List[Dict]:
        """Use AI to filter and rank ads by relevance - GUARANTEES at least 1 relevant ad"""
        if not ads:
            return []
        
        if len(ads) <= max_ads:
            return ads
        
        print(f"\n🎯 AI Ranking {len(ads)} ads for relevance to '{keyword}'...")
        print(f"   Target: Select top {max_ads} most relevant ads (minimum 1 guaranteed)")
        
        # Create a summary of each ad for AI analysis
        ad_summaries = []
        for idx, ad in enumerate(ads):
            summary = {
                'index': idx,
                'brand': ad.get('brand_id', 'Unknown'),
                'title': ad.get('title', ''),
                'description': ad.get('description', ''),
                'niche': ad.get('niche', ''),
                'days_running': self._calculate_days_running(ad),
                'platform': ad.get('publisher_platform', '')
            }
            ad_summaries.append(summary)
        
        # Ask AI to rank by relevance with STRICT requirements
        prompt = f"""CRITICAL TASK: Analyze these {len(ad_summaries)} Facebook ads and select the {max_ads} MOST RELEVANT ads for the keyword "{keyword}".

STRICT REQUIREMENTS:
1. You MUST return EXACTLY {max_ads} indices (or fewer if there are fewer than {max_ads} ads total)
2. You MUST find AT LEAST 1 relevant ad - even if relevance is loose
3. Prioritize ads that directly match "{keyword}" or closely related services/products
4. Consider "days_running" - longer running ads are likely winners

RANKING CRITERIA (in order of importance):
1. **Direct Match**: Exact or near-exact match to "{keyword}"
2. **Days Running**: Longer = proven winner (prioritize 30+ days)
3. **Clear Copy**: Professional title/description
4. **Strong CTA**: Call-to-action present
5. **Complete Info**: All fields filled

Ads to analyze:
{json.dumps(ad_summaries[:100], indent=2)}

Return ONLY valid JSON with EXACTLY {max_ads} indices (most relevant first):
{{"relevant_indices": [3, 7, 1, 15, 22, 8, 12, 5, 18, 25]}}

IMPORTANT: 
- Must return array of integers
- Must be {max_ads} indices (unless fewer ads available)
- First index should be MOST relevant
- Do NOT skip this - find the best matches even if not perfect"""

        try:
            response = self.gemini_client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json")
            )
            
            result = json.loads(response.text)
            relevant_indices = result.get('relevant_indices', [])
            
            # Validate we got at least 1 index
            if not relevant_indices:
                print(f"  ⚠️  AI returned empty - using fallback (longest running)")
                return sorted(ads, key=lambda x: self._calculate_days_running(x), reverse=True)[:max_ads]
            
            # Filter ads based on AI ranking
            filtered_ads = [ads[idx] for idx in relevant_indices if idx < len(ads)]
            
            if not filtered_ads:
                print(f"  ⚠️  Invalid indices - using fallback")
                return sorted(ads, key=lambda x: self._calculate_days_running(x), reverse=True)[:max_ads]
            
            print(f"  ✅ AI selected {len(filtered_ads)} most relevant ads")
            print(f"  📊 Top ad running for: {self._calculate_days_running(filtered_ads[0])} days")
            return filtered_ads
            
        except Exception as e:
            print(f"  ⚠️  AI ranking failed: {e}")
            print(f"  📊 Using fallback: sorting by running duration")
            # Fallback: ALWAYS return at least the longest-running ad
            sorted_ads = sorted(ads, key=lambda x: self._calculate_days_running(x), reverse=True)
            return sorted_ads[:max_ads]
    
    def simulate_ad_metrics(self, days_running: int, is_original: bool = True) -> Dict:
        """
        Simulate realistic ad performance metrics based on days running
        Longer-running ads = better metrics (proven performers)
        """
        import random
        
        # Base metrics on how long ad has been running (proven winners run longer)
        if days_running > 60:
            # Excellent performer (running 60+ days)
            impressions_range = "50K-100K" if is_original else "30K-60K"
            ctr_base = random.uniform(2.5, 4.5) if is_original else random.uniform(2.0, 3.8)
            cpc_base = random.uniform(0.40, 0.80) if is_original else random.uniform(0.50, 0.90)
            performance = "Excellent"
        elif days_running > 30:
            # Good performer (running 30-60 days)
            impressions_range = "25K-50K" if is_original else "15K-35K"
            ctr_base = random.uniform(1.8, 3.0) if is_original else random.uniform(1.5, 2.5)
            cpc_base = random.uniform(0.60, 1.20) if is_original else random.uniform(0.70, 1.40)
            performance = "Good"
        elif days_running > 14:
            # Average performer (running 14-30 days)
            impressions_range = "10K-25K" if is_original else "8K-20K"
            ctr_base = random.uniform(1.2, 2.0) if is_original else random.uniform(1.0, 1.8)
            cpc_base = random.uniform(0.80, 1.50) if is_original else random.uniform(0.90, 1.70)
            performance = "Average"
        else:
            # New/testing (running 7-14 days)
            impressions_range = "5K-15K" if is_original else "3K-10K"
            ctr_base = random.uniform(0.8, 1.5) if is_original else random.uniform(0.7, 1.3)
            cpc_base = random.uniform(1.00, 2.00) if is_original else random.uniform(1.20, 2.20)
            performance = "Testing"
        
        # Variations typically perform slightly worse than originals (not yet optimized)
        if not is_original:
            ctr_base *= 0.85
            cpc_base *= 1.15
        
        return {
            "running_since_days": days_running,
            "impressions": impressions_range,
            "ctr": f"{ctr_base:.2f}%",
            "cpc": f"${cpc_base:.2f}",
            "performance_tier": performance,
            "estimated_spend": self._estimate_spend(impressions_range, cpc_base)
        }
    
    def _estimate_spend(self, impressions_range: str, cpc: float) -> str:
        """Estimate spend based on impressions and CPC"""
        # Parse impressions range (e.g., "50K-100K")
        parts = impressions_range.replace('K', '000').split('-')
        avg_impressions = (int(parts[0]) + int(parts[1])) / 2
        
        # Estimate clicks (impressions * CTR / 100)
        # Using average CTR of 2%
        estimated_clicks = avg_impressions * 0.02
        estimated_spend = estimated_clicks * cpc
        
        if estimated_spend < 1000:
            return f"${int(estimated_spend)}-${int(estimated_spend * 1.3)}"
        else:
            return f"${int(estimated_spend/1000)}K-${int(estimated_spend * 1.3 / 1000)}K"
    
    def extract_original_ad_copy(self, ad: Dict) -> Dict:
        """Extract ad copy from original ad metadata"""
        return {
            "headline": ad.get('title') or ad.get('name') or "N/A",
            "primary_text": ad.get('description') or ad.get('primary_text') or "N/A",
            "description": ad.get('link_description') or "N/A",
            "cta_button": ad.get('cta_text') or ad.get('call_to_action') or "Learn More",
            "cta_type": ad.get('cta_type') or "LEARN_MORE"
        }
    
    def _calculate_days_running(self, ad: Dict) -> int:
        """Calculate how many days an ad has been running"""
        try:
            created_at = ad.get('created_at')
            if not created_at:
                return 0
            
            created = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            
            # Check if ad is still live
            if ad.get('live'):
                delta = datetime.now(created.tzinfo) - created
            else:
                updated_at = ad.get('updated_at')
                if updated_at:
                    updated = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
                    delta = updated - created
                else:
                    delta = datetime.now(created.tzinfo) - created
            
            return delta.days
        except:
            return 0
    
    def upload_to_imagekit(self, file_content: bytes, filename: str, folder: str = "/") -> Dict:
        """Upload file to ImageKit"""
        file_base64 = base64.b64encode(file_content).decode('utf-8')
        data = {
            'file': file_base64,
            'fileName': filename,
            'folder': folder,
            'useUniqueFileName': 'true',
            'isPrivateFile': 'false'
        }
        auth = (self.imagekit_private_key, '')
        
        try:
            response = requests.post(self.imagekit_upload_url, data=data, auth=auth, timeout=60)
            response.raise_for_status()
            result = response.json()
            return {
                'success': True,
                'url': result.get('url'),
                'fileId': result.get('fileId'),
                'name': result.get('name'),
                'thumbnailUrl': result.get('thumbnailUrl'),
                'filePath': result.get('filePath')
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    def analyze_ad_relevance(self, image_url: str, keyword: str, user_prompt: str) -> Dict:
        """
        Analyze if an ad is relevant to the user's needs before generating variations
        
        Args:
            image_url: URL of the ad image
            keyword: The search keyword
            user_prompt: User's business/offer description
            
        Returns:
            Dict with relevance score and reasoning
        """
        try:
            image_bytes = requests.get(image_url, timeout=30).content
        except requests.exceptions.Timeout:
            raise Exception("Timeout downloading image for relevance analysis")
        
        image = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
        
        prompt = f"""Analyze this ad image for relevance to the following criteria:

TARGET KEYWORD: "{keyword}"
USER'S BUSINESS: "{user_prompt}"

TASK: Determine if this ad is worth using as inspiration for the user's business.

CRITERIA:
1. Is this ad actually related to "{keyword}" or a similar service/product?
2. Is the design quality professional and usable as inspiration?
3. Does it have clear visual hierarchy and text?
4. Would this style work for "{user_prompt}"?

Return ONLY valid JSON:
{{
  "is_relevant": true/false,
  "relevance_score": 0-10,
  "reasoning": "Brief explanation of why it is or isn't relevant",
  "design_quality": "poor/fair/good/excellent",
  "has_text": true/false,
  "recommended_for_generation": true/false
}}

Be STRICT - only mark as relevant if:
- The ad is clearly for "{keyword}" or very similar service/product
- Design quality is good or excellent
- Has visible text/copy that can be adapted
- Would make sense as inspiration for "{user_prompt}"
"""
        
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[prompt, image],
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        
        result = json.loads(response.text)
        return result
    
    def analyze_ad_with_vision(self, image_url: str) -> str:
        """Analyze ad image using Gemini Vision"""
        try:
            image_bytes = requests.get(image_url, timeout=30).content
        except requests.exceptions.Timeout:
            raise Exception("Timeout downloading image for analysis")
        
        image = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
        
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                """Analyze this Facebook ad image in EXTREME DETAIL for exact replication:

CRITICAL INSTRUCTIONS: Provide a comprehensive breakdown that would allow someone to recreate this EXACT design.

1. BACKGROUND:
   - Exact color (hex code if possible)
   - Is it solid color, gradient, pattern, or image?
   - If image: describe the photo/scene in detail

2. TEXT LAYOUT (be extremely precise):
   - How many text blocks/lines are there?
   - Exact positioning of each text element (top, center, bottom, left, right)
   - Text alignment (left, center, right)
   - Line breaks and spacing between text blocks
   - Font characteristics: weight (bold, regular, light), size relative to canvas, style (sans-serif, serif)
   - Text color(s)

3. VISUAL ELEMENTS:
   - Any photos, illustrations, graphics, shapes
   - Their exact placement and size
   - Color scheme of visual elements
   - Any overlays or effects

4. LOGO/BRANDING:
   - Exact position (bottom-left, bottom-right, top-left, etc.)
   - Size relative to canvas
   - Style and colors
   - Any text with logo

5. OVERALL COMPOSITION:
   - Visual hierarchy
   - Spacing and margins
   - Design style (minimalist, bold, elegant, playful, etc.)

6. COLOR PALETTE:
   - List all colors used
   - Primary vs accent colors

Be specific enough that I can recreate this EXACTLY.""",
                image
            ]
        )
        return response.text
    
    def generate_variation_prompts(self, ad_description: str, user_prompt: str, company_name: str, original_image_url: str, company_logo_url: Optional[str] = None) -> List[Dict]:
        """Generate 3 variation prompts with complete ad copy structure"""
        try:
            image_bytes = requests.get(original_image_url, timeout=30).content
        except requests.exceptions.Timeout:
            raise Exception("Timeout downloading reference image")
        
        original_ad_image = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
        
        # Download logo if provided
        logo_image = None
        logo_instruction = ""
        if company_logo_url:
            try:
                print(f"  📥 Downloading company logo...")
                logo_bytes = requests.get(company_logo_url, timeout=30).content
                logo_image = types.Part.from_bytes(data=logo_bytes, mime_type="image/png")
                logo_instruction = """

COMPANY LOGO (see Image 2):
✅ I'm showing you the company logo as a separate image
✅ You MUST include this EXACT logo in the generated ad designs
✅ Place the logo in corner (top-left, top-right, or bottom-right)
✅ Logo should be small but clearly visible (~10-15% of image height)
✅ Maintain logo's original colors and design
"""
            except Exception as e:
                print(f"  ⚠️  Could not download logo: {e}")
        
        system_prompt = f"""You are an expert Facebook ad copywriter and designer. Analyze this ad and create 3 COMPLETE ad variations with ALL copy elements.

USER'S BUSINESS: {user_prompt}
COMPANY NAME: {company_name}{logo_instruction}

YOUR TASK:
Create 3 complete ad variations with FULL ad copy structure for Facebook/Instagram.

For EACH variation, provide:

1. **headline**: Main hook (5-10 words max) - The bold text that grabs attention
2. **primary_text**: Main body copy (125 characters max) - The description above the image
3. **description**: Link description (30 words max) - The text below the headline
4. **cta_button**: Call-to-action button text (2-4 words) - e.g., "Learn More", "Shop Now", "Sign Up"
5. **cta_type**: CTA category - Choose from: SHOP_NOW, LEARN_MORE, SIGN_UP, GET_QUOTE, DOWNLOAD, BOOK_NOW, CONTACT_US, APPLY_NOW
6. **image_prompt**: Detailed prompt for image generation (recreate original ad style with new copy)

CRITICAL AD COPY RULES:
✅ Headline: Attention-grabbing, benefit-focused, 5-10 words
✅ Primary Text: Conversational, addresses pain/desire, includes social proof if relevant, 125 chars max
✅ Description: Supporting details, reinforces offer, 30 words max
✅ CTA Button: Action-oriented, clear next step, 2-4 words
✅ Each variation must have a DIFFERENT angle (e.g., benefit-focused, urgency-driven, social proof)

IMAGE PROMPT RULES:
✅ Match EXACT background style from original ad
✅ Match EXACT text positioning and font style
✅ Include the new ad copy (headline + key message)
✅ {"Include company logo from Image 2 in corner" if logo_image else "Include company branding"}
✅ Maintain professional ad quality

Return ONLY valid JSON:
{{
  "variations": [
    {{
      "variation_name": "Version 1 - [Emotional Angle]",
      "creative_direction": "Why this approach works",
      "ad_copy": {{
        "headline": "5-10 word attention-grabbing headline",
        "primary_text": "125 char main body copy that hooks and describes",
        "description": "30 word supporting description with details",
        "cta_button": "Learn More",
        "cta_type": "LEARN_MORE"
      }},
      "image_prompt": "Detailed image generation prompt matching original style with new copy and logo"
    }},
    {{
      "variation_name": "Version 2 - [Different Angle]",
      "creative_direction": "Why this approach works",
      "ad_copy": {{
        "headline": "Different 5-10 word headline",
        "primary_text": "Different 125 char body copy",
        "description": "Different 30 word description",
        "cta_button": "Get Started",
        "cta_type": "SIGN_UP"
      }},
      "image_prompt": "Different image prompt..."
    }},
    {{
      "variation_name": "Version 3 - [Different Angle]",
      "creative_direction": "Why this approach works",
      "ad_copy": {{
        "headline": "Third unique headline",
        "primary_text": "Third unique body copy",
        "description": "Third unique description",
        "cta_button": "Shop Now",
        "cta_type": "SHOP_NOW"
      }},
      "image_prompt": "Third image prompt..."
    }}
  ]
}}

IMPORTANT: Return ONLY the JSON, no markdown, no explanation."""

        # Build contents array
        contents = [system_prompt, original_ad_image]
        if logo_image:
            contents.append(logo_image)
        
        response = self.gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=contents,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        
        result = json.loads(response.text)
        return result.get('variations', [])
    
    def generate_image_with_gemini(self, prompt: str, original_image_url: str = None, company_logo_url: Optional[str] = None, max_retries: int = 3) -> bytes:
        """Generate ad image using Gemini with optional logo"""
        for attempt in range(max_retries):
            try:
                self.image_rate_limiter.wait_if_needed()
                
                contents = []
                
                if original_image_url:
                    try:
                        reference_image_bytes = requests.get(original_image_url, timeout=30).content
                    except requests.exceptions.Timeout:
                        raise Exception("Timeout downloading reference image")
                    
                    reference_image = types.Part.from_bytes(data=reference_image_bytes, mime_type="image/jpeg")
                    contents.append("REFERENCE IMAGE - Recreate this exact design style:")
                    contents.append(reference_image)
                
                # Add company logo if provided
                if company_logo_url:
                    try:
                        logo_bytes = requests.get(company_logo_url, timeout=30).content
                        logo_image = types.Part.from_bytes(data=logo_bytes, mime_type="image/png")
                        contents.append("COMPANY LOGO - Include this logo in the corner of the ad:")
                        contents.append(logo_image)
                    except Exception as e:
                        print(f"  ⚠️  Could not download logo for image generation: {e}")
                
                contents.append(prompt)
                
                response = self.gemini_client.models.generate_content(
                    model="gemini-2.5-flash-image",
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_modalities=['Image'],
                        image_config=types.ImageConfig(aspect_ratio="1:1")
                    )
                )
                
                self.image_rate_limiter.record_request()
                
                for part in response.parts:
                    if part.inline_data is not None:
                        return part.inline_data.data
                
                raise Exception("No image generated")
            
            except Exception as e:
                error_str = str(e)
                
                if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str or "quota" in error_str.lower():
                    retry_match = re.search(r'retry in (\d+\.?\d*)s', error_str)
                    
                    if retry_match:
                        wait_time = float(retry_match.group(1)) + 2
                    else:
                        wait_time = 60 * (attempt + 1)
                    
                    if attempt < max_retries - 1:
                        print(f"  ⚠️  Rate limit. Waiting {int(wait_time)}s...")
                        time.sleep(wait_time)
                        continue
                    else:
                        raise Exception(f"Rate limit exceeded after {max_retries} attempts")
                else:
                    raise e
        
        raise Exception("Failed to generate image")
    
    def download_image(self, url: str, max_retries: int = 3, timeout: int = 30) -> bytes:
        """Download image from URL"""
        for attempt in range(max_retries):
            try:
                print(f"  📥 Downloading (attempt {attempt + 1}/{max_retries})...")
                response = requests.get(url, timeout=timeout)
                response.raise_for_status()
                return response.content
            except requests.exceptions.Timeout:
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 5
                    print(f"  ⏳ Timeout. Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Download timeout after {max_retries} attempts")
            except requests.exceptions.RequestException as e:
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 5
                    print(f"  ⏳ Error. Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    raise Exception(f"Download failed: {str(e)}")
    
    def save_json_output(self, keyword: str, output_dir: str = "."):
        """Save results as JSON including raw API logs"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save main results
        main_filename = f"{output_dir}/ad_analysis_{keyword.replace(' ', '_')}_{timestamp}.json"
        with open(main_filename, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, indent=2, ensure_ascii=False)
        
        # Save API logs separately
        api_log_filename = f"{output_dir}/api_logs_{keyword.replace(' ', '_')}_{timestamp}.json"
        with open(api_log_filename, 'w', encoding='utf-8') as f:
            json.dump({
                "timestamp": datetime.now().isoformat(),
                "total_api_calls": len(self.api_logs),
                "api_calls": self.api_logs
            }, f, indent=2, ensure_ascii=False)
        
        print(f"📄 Results: {main_filename}")
        print(f"📋 API Logs: {api_log_filename}")
        
        return main_filename
    
    def run_workflow(
        self,
        keyword: str,
        user_prompt: str,
        company_name: str,
        company_logo_url: Optional[str] = None,
        niches: Optional[List[str]] = None,
        platforms: Optional[List[str]] = None,
        languages: Optional[List[str]] = None,
        ad_limit: int = 10,
        output_dir: str = ".",
        max_keywords: int = 5
    ):
        """Main workflow - Keyword discovery + Batch analysis + Relevance filtering"""
        print("\n" + "="*60)
        print("🚀 AD DISCOVERY AGENT V4 - KEYWORD DISCOVERY ONLY")
        print("="*60)
        
        # Set default languages if not provided
        if not languages:
            languages = ["en", "english"]
        
        print(f"🌐 Languages: {', '.join(languages)}")
        
        if company_logo_url:
            print(f"🏢 Company Logo: {company_logo_url[:60]}...")
        
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        folder_name = f"ads_{keyword.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        self.results["metadata"] = {
            "timestamp": timestamp,
            "base_keyword": keyword,
            "user_prompt": user_prompt,
            "company_name": company_name,
            "company_logo_url": company_logo_url,
            "niches": niches,
            "platforms": platforms or ["facebook", "instagram"],
            "languages": languages,
            "discovery_method": "keyword_search_only",
            "filters": {
                "live": True,
                "languages": languages,
                "running_duration_min_days": 7,
                "display_format": "image",
                "order": "longest_running"
            },
            "imagekit_folder": f"/{folder_name}"
        }
        
        # Step 1: Generate semantic keyword variations
        keywords = self.generate_semantic_keywords(keyword, max_keywords)
        self.results["metadata"]["search_keywords"] = keywords
        
        # =================================================================
        # PHASE 1: KEYWORD-BASED DISCOVERY (ONLY METHOD)
        # =================================================================
        print(f"\n{'='*60}")
        print(f"🔍 SEARCHING TOP PERFORMING ADS ON META...")
        print(f"{'='*60}")
        print(f"Keywords: {', '.join(keywords[:3])}{'...' if len(keywords) > 3 else ''}")
        print(f"Filters: 7+ days running, {', '.join(languages)}, image format")
        print(f"")
        
        all_ads = self.search_multiple_keywords(
            keywords=keywords,
            niches=niches,
            platforms=platforms,
            ads_per_keyword=50,  # Get more per keyword since we're not using brands
            languages=languages,  # Use user-specified languages
            running_duration_min_days=7  # At least 7 days running
        )
        
        print(f"\n{'='*60}")
        print(f"✅ FOUND {len(all_ads)} ADS")
        print(f"{'='*60}")
        print(f"Now analyzing relevancy...")
        print(f"")
        
        if not all_ads:
            print("\n❌ No ads found. Try:")
            print("   1. Different keyword")
            print("   2. Broader search (remove niches filter)")
            print("   3. Remove running duration filter")
            print("   4. Different platforms")
            return None
        
        # Step 2: AI-powered relevance ranking
        print(f"\n{'='*60}")
        print(f"PHASE 2: AI RELEVANCE RANKING")
        print(f"Ranking {len(all_ads)} ads by relevance to '{keyword}'...")
        print(f"{'='*60}")
        
        ranked_ads = self.rank_ads_by_relevance(all_ads, keyword, max_ads=ad_limit)
        
        if not ranked_ads:
            print("⚠️  AI ranking returned no ads. Using top ads by running duration.")
            ranked_ads = sorted(all_ads, key=lambda x: self._calculate_days_running(x), reverse=True)[:ad_limit]
        
        print(f"\n{'='*60}")
        print(f"PHASE 3: TOP ADS SELECTED")
        print(f"  📊 Total available: {len(all_ads)}")
        print(f"  ✅ Selected for processing: {len(ranked_ads)}")
        print(f"{'='*60}")
        
# This is the REPLACEMENT CODE for lines 1080-1280 in ad_agent_v4_final.py
# Copy this entire section and replace the old PHASE 4 section

        # =================================================================
        # PHASE 4: BATCH IMAGE DOWNLOAD
        # =================================================================
        print(f"\n{'='*60}")
        print(f"PHASE 4: IMAGE COLLECTION")
        print(f"Downloading {len(ranked_ads)} ad images...")
        print(f"{'='*60}")
        
        ads_with_images = []
        
        for idx, ad in enumerate(ranked_ads, 1):
            brand_info = ad.get('_brand_info', {})
            brand_name = brand_info.get('name') or ad.get('brand_id', 'Unknown')
            days_running = self._calculate_days_running(ad)
            ad_id = ad.get('id')
            
            print(f"\n[{idx}/{len(ranked_ads)}] {brand_name} | {days_running} days")
            
            try:
                # Get image URL
                image_url = ad.get('image') or ad.get('thumbnail') or ad.get('avatar')
                
                if not image_url:
                    full_ad = self.get_ad_details(ad_id, ad_data=ad)
                    if full_ad:
                        image_url = full_ad.get('image') or full_ad.get('thumbnail') or full_ad.get('avatar')
                
                if not image_url:
                    print("  ⚠️  No image URL - skipping")
                    continue
                
                print(f"  📷 Image: {image_url[:60]}...")
                
                # Download
                print("  📥 Downloading...")
                original_image = self.download_image(image_url)
                
                # Upload to ImageKit
                print("  ☁️  Uploading to ImageKit...")
                upload_result = self.upload_to_imagekit(
                    original_image,
                    f"original_{ad_id}.jpg",
                    f"{folder_name}/originals"
                )
                
                if not upload_result.get('success'):
                    print("  ❌ Upload failed")
                    continue
                
                print(f"  ✅ Ready for analysis")
                
                # Store all info for next phase
                ads_with_images.append({
                    "ad_number": idx,
                    "ad_id": ad_id,
                    "ad": ad,
                    "brand_name": brand_name,
                    "brand_info": brand_info,
                    "days_running": days_running,
                    "original_image_url": image_url,
                    "imagekit_url": upload_result['url'],
                    "imagekit_thumbnail": upload_result.get('thumbnailUrl'),
                    "imagekit_file_id": upload_result.get('fileId')
                })
                
            except Exception as e:
                print(f"  ❌ Error: {e}")
                continue
        
        if not ads_with_images:
            print("\n❌ No images downloaded successfully!")
            return None
        
        print(f"\n{'='*60}")
        print(f"✅ Successfully downloaded: {len(ads_with_images)}/{len(ranked_ads)} images")
        print(f"{'='*60}")
        
        # =================================================================
        # PHASE 5: RELEVANCE ANALYSIS (ALL IMAGES)
        # =================================================================
        print(f"\n{'='*60}")
        print(f"🔍 CHECKING RELEVANCY...")
        print(f"Analyzing {len(ads_with_images)} downloaded images for relevance to '{keyword}'")
        print(f"{'='*60}")
        
        relevant_ads = []
        irrelevant_ads = []
        
        for idx, item in enumerate(ads_with_images, 1):
            print(f"\n[{idx}/{len(ads_with_images)}] Analyzing: {item['brand_name']}")
            
            try:
                # Analyze relevance
                relevance = self.analyze_ad_relevance(
                    item['imagekit_url'],
                    keyword,
                    user_prompt
                )
                
                score = relevance.get('relevance_score', 0)
                is_relevant = relevance.get('recommended_for_generation', False)
                reasoning = relevance.get('reasoning', '')
                
                print(f"\n  RELEVANCY SCORE: {score}/10 {'✅ GOOD' if score >= 7 else '⚠️ MEDIUM' if score >= 5 else '❌ POOR'}")
                print(f"  Reasoning: {reasoning[:100]}{'...' if len(reasoning) > 100 else ''}")
                
                if is_relevant and score >= 6:
                    print(f"  ✅ RELEVANT - Will generate variations")
                    item['relevance_analysis'] = relevance
                    relevant_ads.append(item)
                else:
                    print(f"  ❌ NOT RELEVANT - Skipping generation")
                    item['relevance_analysis'] = relevance
                    irrelevant_ads.append(item)
                    
                    # Save irrelevant ad to results (no variations)
                    self.results["ads"].append({
                        "ad_number": item['ad_number'],
                        "ad_id": item['ad_id'],
                        "ad_metadata": {
                            "brand_name": item['brand_name'],
                            "days_running": item['days_running'],
                            "title": item['ad'].get('title'),
                            "platform": item['ad'].get('publisher_platform')
                        },
                        "original_ad": {
                            "url": item['imagekit_url'],
                            "thumbnailUrl": item['imagekit_thumbnail'],
                            "fileId": item['imagekit_file_id'],
                            "original_source_url": item['original_image_url']
                        },
                        "relevance_analysis": relevance,
                        "status": "skipped_irrelevant",
                        "generated_variations": []
                    })
                
            except Exception as e:
                print(f"  ⚠️  Analysis error: {e}")
                continue
        
        print(f"\n{'='*60}")
        print(f"ANALYSIS COMPLETE:")
        print(f"  ✅ Relevant: {len(relevant_ads)}")
        print(f"  ❌ Irrelevant: {len(irrelevant_ads)}")
        print(f"  📊 Will generate for: {len(relevant_ads)} ads")
        print(f"{'='*60}")
        
        if not relevant_ads:
            print("\n⚠️  No relevant ads found! All were filtered out.")
            print("\n💡 Try:")
            print("   1. Broader keyword (e.g., 'lawyer' instead of 'divorce lawyer')")
            print("   2. Different niche or remove niche filter")
            print("   3. More keywords (--max-keywords 10)")
            print("   4. Longer time range (--days-back 180)")
            
            # Save results even if no relevant ads
            output_file = self.save_json_output(keyword, output_dir)
            print(f"\n📄 Results saved: {output_file}")
            return output_file
        
        # =================================================================
        # PHASE 6: GENERATE VARIATIONS (ONLY FOR RELEVANT ADS)
        # =================================================================
        print(f"\n{'='*60}")
        print(f"PHASE 6: VARIATION GENERATION")
        print(f"Creating variations for {len(relevant_ads)} relevant ads...")
        print(f"{'='*60}")
        
        self.results["metadata"]["total_ads_discovered"] = len(all_ads)
        self.results["metadata"]["total_ads_downloaded"] = len(ads_with_images)
        self.results["metadata"]["total_ads_relevant"] = len(relevant_ads)
        self.results["metadata"]["total_ads_irrelevant"] = len(irrelevant_ads)
        self.results["metadata"]["total_ads_processed"] = len(relevant_ads)
        
        for idx, item in enumerate(relevant_ads, 1):
            ad = item['ad']
            
            print(f"\n{'='*60}")
            print(f"📊 AD {idx}/{len(relevant_ads)}: {item['brand_name']}")
            print(f"{'='*60}")
            print(f"Relevance Score: {item['relevance_analysis']['relevance_score']}/10")
            print(f"Running: {item['days_running']} days")
            
            # Extract original ad copy
            original_ad_copy = self.extract_original_ad_copy(ad)
            
            # Simulate original ad metrics
            original_metrics = self.simulate_ad_metrics(item['days_running'], is_original=True)
            
            print(f"\n📋 ORIGINAL AD:")
            print(f"  Headline: {original_ad_copy['headline'][:50]}...")
            print(f"  CTA: {original_ad_copy['cta_button']}")
            print(f"\n📈 ORIGINAL METRICS:")
            print(f"  Running: {original_metrics['running_since_days']} days")
            print(f"  Impressions: {original_metrics['impressions']}")
            print(f"  CTR: {original_metrics['ctr']} | CPC: {original_metrics['cpc']}")
            print(f"  Performance: {original_metrics['performance_tier']}")
            
            ad_result = {
                "ad_number": item['ad_number'],
                "ad_id": item['ad_id'],
                "relevance_score": f"{item['relevance_analysis']['relevance_score']}/10",
                "relevance_quality": "Good" if item['relevance_analysis']['relevance_score'] >= 7 else "Medium" if item['relevance_analysis']['relevance_score'] >= 5 else "Poor",
                
                "original": {
                    "ad_copy": original_ad_copy,
                    "image_url": item['imagekit_url'],
                    "image_thumbnail": item['imagekit_thumbnail'],
                    "original_source_url": item['original_image_url']
                },
                
                "original_metrics": original_metrics,
                
                "ad_metadata": {
                    "brand_name": item['brand_name'],
                    "platform": ad.get('publisher_platform'),
                    "niche": ad.get('niche'),
                    "language": ad.get('language'),
                    "live": ad.get('live'),
                    "brand_category": item['brand_info'].get('category') if item.get('brand_info') else None
                },
                
                "variations": [],
                "processing_time": None,
                "status": "processing"
            }
            
            start_time = time.time()
            
            try:
                # Detailed design analysis
                print("🔍 Analyzing design details...")
                ad_description = self.analyze_ad_with_vision(item['imagekit_url'])
                ad_result["ai_analysis"] = ad_description
                
                # Generate variation prompts
                print("🎨 Creating variation prompts...")
                variations = self.generate_variation_prompts(
                    ad_description,
                    user_prompt,
                    company_name,
                    item['imagekit_url'],
                    company_logo_url
                )
                print(f"✅ Generated {len(variations)} variation concepts")
                
                # Generate images for each variation
                for var_idx, variation in enumerate(variations, 1):
                    print(f"\n  🖼️  VARIATION {var_idx}: {variation.get('variation_name', f'V{var_idx}')}")
                    
                    # Simulate variation metrics (slightly worse than original since not yet optimized)
                    variation_metrics = self.simulate_ad_metrics(item['days_running'], is_original=False)
                    
                    variation_result = {
                        "variation_number": var_idx,
                        "variation_name": variation.get('variation_name', f'V{var_idx}'),
                        "creative_direction": variation.get('creative_direction', ''),
                        "ad_copy": variation.get('ad_copy', {}),
                        "expected_metrics": variation_metrics,
                        "image": {},
                        "status": "processing"
                    }
                    
                    print(f"    📝 Headline: {variation.get('ad_copy', {}).get('headline', 'N/A')[:50]}...")
                    print(f"    📝 CTA: {variation.get('ad_copy', {}).get('cta_button', 'N/A')}")
                    print(f"    📊 Expected CTR: {variation_metrics['ctr']} | CPC: {variation_metrics['cpc']}")
                    
                    try:
                        print(f"  🎨 Generating image...")
                        generated_image = self.generate_image_with_gemini(
                            variation['image_prompt'],
                            original_image_url=item['imagekit_url'],
                            company_logo_url=company_logo_url
                        )
                        
                        print(f"  ☁️  Uploading...")
                        generated_upload = self.upload_to_imagekit(
                            generated_image,
                            f"gen_{item['ad_id']}_v{var_idx}.png",
                            f"{folder_name}/generated"
                        )
                        
                        if generated_upload.get('success'):
                            print(f"  ✅ Done: {generated_upload['url'][:50]}...")
                            variation_result["image"] = {
                                "url": generated_upload['url'],
                                "thumbnailUrl": generated_upload.get('thumbnailUrl'),
                                "fileId": generated_upload.get('fileId')
                            }
                            variation_result["status"] = "success"
                        else:
                            print(f"  ❌ Upload failed")
                            variation_result["status"] = "failed"
                            
                    except Exception as e:
                        print(f"  ❌ Generation error: {e}")
                        variation_result["status"] = "error"
                        variation_result["error"] = str(e)
                    
                    ad_result["variations"].append(variation_result)
                
                ad_result["status"] = "success"
                
            except Exception as e:
                print(f"❌ Processing error: {e}")
                ad_result["status"] = "error"
                ad_result["error"] = str(e)
            
            ad_result["processing_time"] = round(time.time() - start_time, 2)
            self.results["ads"].append(ad_result)
        
        # =================================================================
        # SAVE RESULTS
        # =================================================================
        print("\n" + "="*60)
        print("💾 Saving results...")
        output_file = self.save_json_output(keyword, output_dir)
        successful = sum(1 for ad in self.results['ads'] if ad['status'] == 'success')
        skipped = sum(1 for ad in self.results['ads'] if ad['status'] == 'skipped_irrelevant')
        total_vars = sum(len(ad.get('variations', [])) for ad in self.results['ads'])
        success_vars = sum(
            sum(1 for v in ad.get('variations', []) if v.get('status') == 'success')
            for ad in self.results['ads']
        )
        
        print("\n" + "="*60)
        print("✅ COMPLETE!")
        print("="*60)
        print(f"📄 Main Output: {output_file}")
        print(f"📋 API Logs: {output_file.replace('ad_analysis_', 'api_logs_')}")
        print(f"☁️  ImageKit Folder: {folder_name}")
        print(f"")
        print(f"📊 DISCOVERY STATISTICS:")
        print(f"  🔍 Keywords searched: {len(keywords)}")
        print(f"  📦 Total ads found: {len(all_ads)}")
        print(f"  🌐 API calls made: {len(self.api_logs)}")
        print(f"  ⏱️  Filters: 7+ days running, {', '.join(languages)}, image format, longest_running")
        print(f"")
        print(f"📥 PROCESSING STATISTICS:")
        print(f"  📥 Images downloaded: {len(ads_with_images)}")
        print(f"  ✅ Relevant ads: {len(relevant_ads)}")
        print(f"  ❌ Irrelevant (skipped): {skipped}")
        print(f"  🎨 Successfully generated: {successful}/{len(relevant_ads)}")
        print(f"  🖼️  Total variations: {success_vars}/{total_vars}")
        print(f"")
        print(f"💰 API SAVINGS:")
        print(f"  Skipped generation for {skipped} irrelevant ads")
        print(f"  (~{skipped * 3} image generations saved!)")
        print("")
        
        return output_file
        print(f"✅ Ads processed: {successful}/{len(self.results['ads'])}")
        print(f"🎨 Variations: {success_vars}/{total_vars}\n")
        
        return output_file


def main():
    parser = argparse.ArgumentParser(
        description='Facebook Ad Discovery Agent V4 - Keyword Discovery with Strict Filters'
    )
    parser.add_argument('--keyword', '-k', required=True, help='Base search keyword')
    parser.add_argument('--prompt', '-p', required=True, help='Your business/offer description')
    parser.add_argument('--company', '-c', required=True, help='Company name for branding')
    parser.add_argument('--company-logo-url', help='ImageKit URL of your company logo (optional)')
    parser.add_argument('--limit', '-l', type=int, default=10, help='Ads to process (default: 10)')
    parser.add_argument('--max-keywords', type=int, default=5, help='Max keyword variations (default: 5)')
    parser.add_argument('--niches', nargs='+', help='Filter by niches (e.g., business/professional beauty)')
    parser.add_argument('--platforms', nargs='+', default=['facebook', 'instagram'], 
                       help='Platforms to search (default: facebook instagram)')
    parser.add_argument('--languages', nargs='+', default=['en', 'english'],
                       help='Languages to search (default: en english). Examples: en, french, spanish, german, etc.')
    parser.add_argument('--output-dir', '-o', default='.', help='Output directory')
    parser.add_argument('--foreplay-key', default=None)
    parser.add_argument('--gemini-key', default=None)
    parser.add_argument('--imagekit-public-key', default=None)
    parser.add_argument('--imagekit-private-key', default=None)
    
    args = parser.parse_args()
    
    foreplay_key = args.foreplay_key or os.getenv('FOREPLAY_API_KEY')
    gemini_key = args.gemini_key or os.getenv('GEMINI_API_KEY')
    imagekit_public = args.imagekit_public_key or os.getenv('IMAGEKIT_PUBLIC_KEY')
    imagekit_private = args.imagekit_private_key or os.getenv('IMAGEKIT_PRIVATE_KEY')
    
    if not all([foreplay_key, gemini_key, imagekit_public, imagekit_private]):
        print("❌ Missing API keys. Set environment variables or use --flags:")
        print("   FOREPLAY_API_KEY (required)")
        print("   GEMINI_API_KEY (required)")
        print("   IMAGEKIT_PUBLIC_KEY (required)")
        print("   IMAGEKIT_PRIVATE_KEY (required)")
        sys.exit(1)
    
    agent = AdCompetitorAgent(foreplay_key, gemini_key, imagekit_public, imagekit_private)
    agent.run_workflow(
        keyword=args.keyword,
        user_prompt=args.prompt,
        company_name=args.company,
        company_logo_url=args.company_logo_url,
        niches=args.niches,
        platforms=args.platforms,
        languages=args.languages,
        ad_limit=args.limit,
        output_dir=args.output_dir,
        max_keywords=args.max_keywords
    )


if __name__ == '__main__':
    main()