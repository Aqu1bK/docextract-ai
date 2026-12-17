#!/usr/bin/env python3
"""Create Supabase Auth users for the demo accounts.

This script uses the Supabase Auth Admin API to create the 4 demo users
(admin, reviewer, uploader, viewer) with auto-confirmed emails. It's
idempotent: running it multiple times is safe (existing users are skipped).

Requirements:
  - SUPABASE_URL environment variable (e.g., https://xxx.supabase.co)
  - SUPABASE_SERVICE_ROLE_KEY environment variable (from Dashboard → Settings → API)

Usage:
  export SUPABASE_URL="https://your-project.supabase.co"
  export SUPABASE_SERVICE_ROLE_KEY="eyJ..."
  python scripts/create_auth_users.py

Or with .env file:
  source .env
  python scripts/create_auth_users.py
"""

import json
import os
import sys
from urllib import request, error

DEMO_USERS = [
    {"email": "admin@demo.docextract.ai", "password": "DemoAdmin123!"},
    {"email": "reviewer@demo.docextract.ai", "password": "DemoReviewer123!"},
    {"email": "uploader@demo.docextract.ai", "password": "DemoUploader123!"},
    {"email": "viewer@demo.docextract.ai", "password": "DemoViewer123!"},
]


def create_user(supabase_url: str, service_role_key: str, email: str, password: str) -> bool:
    """Create a single user via Supabase Admin API.
    
    Returns True if created, False if already exists or error.
    """
    url = f"{supabase_url}/auth/v1/admin/users"
    headers = {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "email": email,
        "password": password,
        "email_confirm": True,  # Auto-confirm email (skip verification)
        "user_metadata": {"full_name": email.split("@")[0].title()},
    }
    
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    
    try:
        with request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                print(f"✓ Created: {email}")
                return True
            else:
                print(f"✗ Failed ({resp.status}): {email}")
                return False
    except error.HTTPError as e:
        if e.code == 422:
            # User already exists (duplicate email)
            print(f"⊘ Skipped (exists): {email}")
            return True
        else:
            print(f"✗ HTTP Error ({e.code}): {email} — {e.reason}")
            return False
    except Exception as e:
        print(f"✗ Error: {email} — {e}")
        return False


def main():
    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    
    if not supabase_url or not service_role_key:
        print("Error: SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set")
        print("\nSet them via environment variables or .env file:")
        print("  export SUPABASE_URL='https://your-project.supabase.co'")
        print("  export SUPABASE_SERVICE_ROLE_KEY='eyJ...'")
        sys.exit(1)
    
    print(f"Creating {len(DEMO_USERS)} demo users in {supabase_url}...\n")
    
    created = 0
    for user in DEMO_USERS:
        if create_user(supabase_url, service_role_key, user["email"], user["password"]):
            created += 1
    
    print(f"\n✓ Done: {created}/{len(DEMO_USERS)} users ready")
    return 0 if created == len(DEMO_USERS) else 1


if __name__ == "__main__":
    sys.exit(main())