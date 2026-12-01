#!/bin/bash
set -e

echo "Installing minio Python library..."
pip install --no-cache-dir 'minio>=7.2'

echo "Creating bucket..."
python3 <<'PYEOF'
import time
from minio import Minio
from minio.error import S3Error

# Retry logic for S3 readiness
for attempt in range(30):
    try:
        client = Minio(
            "s3:8333",
            access_key="minioadmin",
            secret_key="minioadmin123",
            secure=False,
        )
        
        # Check if bucket exists, create if not
        bucket_name = "documents"
        if not client.bucket_exists(bucket_name):
            client.make_bucket(bucket_name)
            print(f"✓ Created bucket: {bucket_name}")
        else:
            print(f"✓ Bucket already exists: {bucket_name}")
        
        print("✓ S3 initialization complete")
        break
        
    except Exception as e:
        print(f"Attempt {attempt + 1}/30: {e}")
        if attempt == 29:
            print("✗ Failed to connect to S3 after 30 attempts")
            exit(1)
        time.sleep(2)
PYEOF