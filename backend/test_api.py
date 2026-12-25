from fastapi.testclient import TestClient
import sys
import os

sys.path.insert(0, os.path.abspath("backend/src"))
from api.main import app
import json

client = TestClient(app)

def run_tests():
    print("=== Testing FastAPI Endpoints ===")
    
    # 1. State Endpoint
    resp = client.get("/api/state")
    print(f"\n[GET /api/state] Status: {resp.status_code}")
    print(json.dumps(resp.json(), indent=2))
    
    # 2. Change Mode
    resp = client.post("/api/mode", json={"mode": "LIVE_TRADE"})
    print(f"\n[POST /api/mode] Status: {resp.status_code}")
    print(json.dumps(resp.json(), indent=2))
    
    # 3. Enable Kill Switch
    resp = client.post("/api/kill_switch", json={"active": True})
    print(f"\n[POST /api/kill_switch] Status: {resp.status_code}")
    print(json.dumps(resp.json(), indent=2))
    
    # 4. Fetch Race Details (M-Law Badges, Pace, Shock Texts)
    race_id = "202611220501"
    resp = client.get(f"/api/races/{race_id}")
    print(f"\n[GET /api/races/{race_id}] Status: {resp.status_code}")
    data = resp.json()
    # 簡略化のため先頭2頭のみ出力
    data['horses'] = data['horses'][:2]
    print(json.dumps(data, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    run_tests()
    # 5. Fetch Live Races List
    resp = client.get("/api/races")
    print(f"\n[GET /api/races] Status: {resp.status_code}")
    print(json.dumps(resp.json(), indent=2, ensure_ascii=False))