import sys
import json
import time
import httpx

# Map the sample input to the expected API schema
input_data = {
    "origin": {"lat": 8.9296802, "lon": 7.3192551},
    "destination": {"lat": 10.3734786, "lon": 9.7300296},
    "critical_temp": 25,
    "departure_time": 1780470000
}

def main():
    client = httpx.Client(base_url="http://127.0.0.1:8000", timeout=None)
    
    # Wait for server
    for _ in range(15):
        try:
            if client.get("/api/v1/health").status_code == 200:
                print("Server is up!")
                break
        except httpx.ConnectError:
            time.sleep(1)
    else:
        print("Server did not start in time.")
        sys.exit(1)
        
    print("Submitting job...")
    resp = client.post("/api/v1/optimize", json=input_data)
    if resp.status_code != 202:
        print("Failed to submit:", resp.status_code, resp.text)
        sys.exit(1)
        
    data = resp.json()
    job_id = data["job_id"]
    print(f"Job submitted. ID: {job_id}")
    
    while True:
        poll_resp = client.get(f"/api/v1/optimize/{job_id}")
        poll_data = poll_resp.json()
        status = poll_data.get("status")
        print(f"Status: {status}")
        
        if status in ("completed", "failed"):
            with open("/home/ubuntu/ofemini/ouput.json", "w") as f:
                json.dump(poll_data, f, indent=2)
            print("Saved response to ouput.json")
            break
        time.sleep(3)

if __name__ == "__main__":
    main()
