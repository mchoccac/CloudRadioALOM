import asyncio
import websockets
import json
import time

WS_URL = "ws://localhost:8000/ws/status"
TEST_RELAY_URL = "http://stream.srg-ssr.ch/m/rsj/mp3_128"  # Radio Swiss Jazz

async def test_relay():
    print(f"Connecting to {WS_URL}...")
    try:
        async with websockets.connect(WS_URL) as ws:
            print("Connected! Waiting for initial status...")
            
            # Flush initial messages (just read one to confirm connection)
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
                
            print("\n[0] Adding dummy track and starting playback...")
            await ws.send(json.dumps({
                "action": "add_to_queue",
                "filename": "HRS19-10.mp3"
            }))
            await asyncio.sleep(1)
            await ws.send(json.dumps({"action": "play"}))
            await asyncio.sleep(1)
            
            print("\n[1] Starting GLOBAL_RELAY...")
            await ws.send(json.dumps({
                "action": "set_relay",
                "mode": "GLOBAL",
                "url": TEST_RELAY_URL
            }))
            
            # Wait for ACTIVE status
            active = False
            t_start = time.time()
            while time.time() - t_start < 15:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                data = json.loads(msg)
                if data.get("engine_state") == "GLOBAL_RELAY" and data.get("relay_status") == "ACTIVE":
                    active = True
                    break
            
            if not active:
                print("Failed to reach ACTIVE state.")
                return

            print("Relay is ACTIVE. Waiting 3 seconds for buffer to fill...")
            await asyncio.sleep(3)
            
            print("\n[2] Simulating Network Drop (Chaos Engineering)...")
            await ws.send(json.dumps({
                "action": "simulate_relay_drop",
                "drop": True
            }))
            
            # Check for fallback
            fallback_triggered = False
            t_start = time.time()
            while time.time() - t_start < 10:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                data = json.loads(msg)
                if data.get("engine_state") == "GLOBAL_FALLBACK":
                    fallback_triggered = True
                    print(f"✅ Success! Fallback triggered in {time.time() - t_start:.2f}s")
                    break
            
            if not fallback_triggered:
                print("❌ Failed: Fallback was not triggered within 10 seconds.")
                
            print("\n[3] Restoring Network Connection...")
            await ws.send(json.dumps({
                "action": "simulate_relay_drop",
                "drop": False
            }))
            
            # Check for recovery
            recovered = False
            t_start = time.time()
            while time.time() - t_start < 10:
                msg = await ws.recv()
                data = json.loads(msg)
                if data.get("engine_state") == "GLOBAL_RELAY" and data.get("relay_status") == "ACTIVE":
                    recovered = True
                    print(f"✅ Success! Auto-recovered to Relay in {time.time() - t_start:.2f}s")
                    break
                    
            if not recovered:
                print("❌ Failed: Did not recover to GLOBAL_RELAY.")
                
            print("\n[4] Stopping Relay...")
            await ws.send(json.dumps({
                "action": "set_relay",
                "mode": "NONE"
            }))
            print("Test Complete.")
            
    except ConnectionRefusedError:
        print(f"Connection refused. Is the backend running on {WS_URL}?")

if __name__ == "__main__":
    asyncio.run(test_relay())
