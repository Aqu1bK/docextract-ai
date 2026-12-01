import jwt
import sys

if len(sys.argv) < 2:
    print("Usage: python debug_jwt.py <your_supabase_access_token>")
    sys.exit(1)

token = sys.argv[1]

try:
    # Decode without verification to inspect claims
    header = jwt.get_unverified_header(token)
    payload = jwt.decode(token, options={"verify_signature": False})
    
    print("--- JWT HEADER ---")
    print(f"alg: {header.get('alg')}")
    print(f"kid: {header.get('kid')}")
    
    print("\n--- JWT PAYLOAD ---")
    print(f"iss: {payload.get('iss')}")
    print(f"aud: {payload.get('aud')}")
    print(f"email: {payload.get('email')}")
    print(f"sub: {payload.get('sub')}")
    
except Exception as e:
    print(f"Error decoding token: {e}")