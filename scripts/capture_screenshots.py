"""Capture crisp real browser screenshots of every tab & workflow via Chrome/Edge CDP."""
import asyncio
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

import requests
import websockets

BASE_DIR = Path(__file__).resolve().parent.parent
SHOTS_DIR = BASE_DIR / "docs" / "screenshots"
SHOTS_DIR.mkdir(parents=True, exist_ok=True)

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def find_browser() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists():
            return c
    raise FileNotFoundError("Chrome or Edge executable not found.")


async def cdp_call(ws, msg_id: int, method: str, params=None):
    payload = {"id": msg_id, "method": method, "params": params or {}}
    await ws.send(json.dumps(payload))
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if data.get("id") == msg_id:
            if "error" in data:
                raise RuntimeError(f"CDP error on {method}: {data['error']}")
            return data.get("result", {})


async def capture_png(ws, msg_id: int, path: Path, full_page: bool = False):
    params = {"format": "png"}
    if full_page:
        layout = await cdp_call(ws, msg_id, "Page.getLayoutMetrics")
        msg_id += 1
        cs = layout.get("cssContentSize") or layout.get("contentSize")
        params["captureBeyondViewport"] = True
        params["clip"] = {
            "x": 0,
            "y": 0,
            "width": max(1440, int(cs["width"])),
            "height": max(900, min(1400, int(cs["height"]))),
            "scale": 1,
        }
    res = await cdp_call(ws, msg_id, "Page.captureScreenshot", params)
    path.write_bytes(base64.b64decode(res["data"]))
    print(f"Captured {path.name} ({path.stat().st_size:,} bytes)")
    return msg_id + 1


async def eval_js(ws, msg_id: int, expr: str):
    await cdp_call(ws, msg_id, "Runtime.evaluate", {"expression": expr, "awaitPromise": True})
    return msg_id + 1


async def run_capture():
    # Start uvicorn server in-process group
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
        cwd=str(BASE_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    browser = None
    try:
        # Wait for FastAPI ready
        for _ in range(40):
            try:
                r = requests.get("http://127.0.0.1:8765/api/health", timeout=1)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("FastAPI server failed to start.")

        # Ensure clean baseline before taking overview shots
        requests.post("http://127.0.0.1:8765/api/reset-simulations", timeout=5)
        requests.post("http://127.0.0.1:8765/api/ai/toggle", json={"enabled": True}, timeout=5)

        exe = find_browser()
        user_data = BASE_DIR / ".chrome_tmp"
        browser = subprocess.Popen(
            [
                exe,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--remote-debugging-port=9222",
                f"--user-data-dir={user_data}",
                "--window-size=1440,900",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Wait for CDP target
        ws_url = None
        for _ in range(40):
            try:
                tabs = requests.get("http://127.0.0.1:9222/json/list", timeout=1).json()
                page = next((t for t in tabs if t.get("type") == "page"), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.25)
        if not ws_url:
            raise RuntimeError("Browser CDP debugger did not come up.")

        async with websockets.connect(ws_url, max_size=25 * 1024 * 1024) as ws:
            mid = 1
            await cdp_call(ws, mid, "Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            mid += 1
            await cdp_call(ws, mid, "Page.navigate", {"url": "http://127.0.0.1:8765"})
            mid += 1
            await asyncio.sleep(1.8)

            # 1. Incident Overview (with DAG visible)
            mid = await capture_png(ws, mid, SHOTS_DIR / "01_incident_overview.png", full_page=True)

            # 2. Observability & Logs
            mid = await eval_js(ws, mid, "switchTab('observability')")
            await asyncio.sleep(1.0)
            mid = await capture_png(ws, mid, SHOTS_DIR / "02_observability_logs.png", full_page=True)

            # 3. Incident Deep-Dive INC-03 (Payment Reconciliation + AI Fallback)
            mid = await eval_js(ws, mid, "loadDeepDive('INC-03'); switchTab('deepdive');")
            await asyncio.sleep(1.1)
            mid = await capture_png(ws, mid, SHOTS_DIR / "03_incident_deep_dive_inc03.png", full_page=True)

            # 4. Schema Drift INC-04
            mid = await eval_js(ws, mid, "loadDeepDive('INC-04');")
            await asyncio.sleep(1.0)
            mid = await capture_png(ws, mid, SHOTS_DIR / "04_schema_drift_inc04.png", full_page=True)

            # 5. Late-Arriving Data / Watermark INC-05
            mid = await eval_js(ws, mid, "loadDeepDive('INC-05');")
            await asyncio.sleep(1.0)
            mid = await capture_png(ws, mid, SHOTS_DIR / "05_watermark_late_data_inc05.png", full_page=True)

            # 6. AI Disabled / Degraded Deterministic Mode (AT-07)
            mid = await eval_js(ws, mid, """
                (async () => {
                    await fetch('/api/ai/toggle', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({enabled:false})});
                    await loadOverview();
                    await loadDeepDive('INC-03');
                })();
            """)
            await asyncio.sleep(1.2)
            mid = await capture_png(ws, mid, SHOTS_DIR / "06_ai_disabled_degraded_mode.png", full_page=True)

            # Re-enable AI and execute real recoveries for INC-01..INC-06 + rejection + idempotent replay
            mid = await eval_js(ws, mid, """
                (async () => {
                    await fetch('/api/ai/toggle', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({enabled:true})});
                    for (const id of ['INC-01','INC-02','INC-03','INC-04','INC-05','INC-06']) {
                        await fetch('/api/incidents/' + id + '/recover', {
                            method:'POST',
                            headers:{'Content-Type':'application/json'},
                            body: JSON.stringify({
                                approver_name:'Javeed Basha',
                                approver_role:'Lead Data Reliability Engineer',
                                approval_note:'Verified evidence and checksums. Approved safe staging recovery.',
                                human_approved:true
                            })
                        });
                    }
                    await fetch('/api/incidents/INC-03/reject', {
                        method:'POST',
                        headers:{'Content-Type':'application/json'},
                        body: JSON.stringify({
                            action_id:'INC03-REJ-1',
                            action_name:'AI-Suggested Auto-Adjust Payment Amounts',
                            approver_name:'Javeed Basha',
                            approver_role:'Finance Reconciliation Lead',
                            reason:'Rejected per audit policy: never auto-modify payment ledger without bank settlement.'
                        })
                    });
                    await loadOverview();
                    switchTab('recovery');
                })();
            """)
            await asyncio.sleep(1.6)
            mid = await eval_js(ws, mid, """
                (async () => {
                    document.getElementById('btn-idempotent-demo').click();
                    await new Promise(r => setTimeout(r, 400));
                    document.getElementById('approval-checkbox').checked = true;
                })();
            """)
            await asyncio.sleep(0.9)
            mid = await capture_png(ws, mid, SHOTS_DIR / "07_recovery_scorecard_and_gate.png", full_page=True)

            # 8. Audit Trail, Batch Registry & Raw SHA-256 Integrity
            mid = await eval_js(ws, mid, "switchTab('audit')")
            await asyncio.sleep(1.0)
            mid = await capture_png(ws, mid, SHOTS_DIR / "08_audit_trail_and_integrity.png", full_page=True)

    finally:
        if browser:
            browser.terminate()
            try:
                browser.wait(timeout=5)
            except Exception:
                browser.kill()
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
        # Clean temp chrome profile
        import shutil
        tmp_dir = BASE_DIR / ".chrome_tmp"
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(run_capture())
