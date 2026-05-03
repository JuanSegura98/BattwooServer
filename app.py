from flask import Flask, request, jsonify, render_template_string
from collections import deque
from datetime import datetime, timezone
from threading import Lock
import os

app = Flask(__name__)

latest_samples = {}
recent_samples = deque(maxlen=1000)
lock = Lock()


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


@app.post("/api/samples")
def receive_samples():
    payload = request.get_json(force=True)

    if isinstance(payload, list):
        samples = payload
    else:
        samples = [payload]

    received_at = utc_now_iso()

    with lock:
        for sample in samples:
            can_id = sample.get("canId", "unknown")

            sample["_serverReceivedUtc"] = received_at

            latest_samples[can_id] = sample
            recent_samples.append(sample)

            signal_count = len(sample.get("signals", []))
            print(f"[{received_at}] {can_id} signals={signal_count}")

    return jsonify({
        "ok": True,
        "received": len(samples)
    })


@app.get("/api/latest")
def latest():
    with lock:
        return jsonify(latest_samples)


@app.get("/api/recent")
def recent():
    with lock:
        return jsonify(list(recent_samples))


@app.get("/api/health")
def health():
    with lock:
        return jsonify({
            "ok": True,
            "knownCanIds": len(latest_samples),
            "recentSamples": len(recent_samples),
            "serverUtc": utc_now_iso()
        })


@app.get("/")
def dashboard():
    return render_template_string("""
<!DOCTYPE html>
<html>
<head>
    <title>Battery Proxy POC</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 24px;
            background: #111;
            color: #eee;
        }

        h1 {
            margin-bottom: 4px;
        }

        .subtitle {
            color: #aaa;
            margin-bottom: 20px;
        }

        .status {
            margin-bottom: 20px;
            padding: 12px;
            background: #1e1e1e;
            border: 1px solid #333;
            border-radius: 8px;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
            gap: 16px;
        }

        .card {
            background: #1b1b1b;
            border: 1px solid #333;
            border-radius: 10px;
            padding: 14px;
        }

        .card h2 {
            margin-top: 0;
            font-size: 18px;
            color: #6dd6ff;
        }

        .meta {
            font-size: 13px;
            color: #aaa;
            margin-bottom: 12px;
        }

        .signal {
            display: flex;
            justify-content: space-between;
            border-top: 1px solid #333;
            padding: 6px 0;
            gap: 12px;
        }

        .signal-name {
            color: #ddd;
        }

        .signal-value {
            font-weight: bold;
            color: #9cff9c;
            text-align: right;
        }

        .raw {
            color: #888;
            font-size: 12px;
            margin-left: 6px;
        }

        .empty {
            color: #aaa;
        }
    </style>
</head>
<body>
    <h1>Battery Proxy POC</h1>
    <div class="subtitle">ESP32 CAN → BLE → Raspberry Pi → Flask server</div>

    <div class="status">
        <div><strong>Status:</strong> <span id="status">loading...</span></div>
        <div><strong>Last update:</strong> <span id="lastUpdate">-</span></div>
        <div><strong>Known CAN IDs:</strong> <span id="knownCanIds">0</span></div>
    </div>

    <div id="content" class="grid">
        <div class="empty">Waiting for samples...</div>
    </div>

<script>
async function loadLatest() {
    try {
        const response = await fetch("/api/latest");
        const data = await response.json();

        const canIds = Object.keys(data).sort();
        document.getElementById("status").textContent = "receiving";
        document.getElementById("lastUpdate").textContent = new Date().toLocaleTimeString();
        document.getElementById("knownCanIds").textContent = canIds.length;

        const content = document.getElementById("content");

        if (canIds.length === 0) {
            content.innerHTML = '<div class="empty">Waiting for samples...</div>';
            return;
        }

        let html = "";

        for (const canId of canIds) {
            const sample = data[canId];
            const signals = sample.signals || [];

            html += `
                <div class="card">
                    <h2>${escapeHtml(canId)}</h2>
                    <div class="meta">
                        CAN timestamp: ${escapeHtml(sample.canTimestampMs)} ms<br>
                        DLC: ${escapeHtml(sample.dlc)}<br>
                        Proxy UTC: ${escapeHtml(sample.proxyTimestampUtc)}<br>
                        Server UTC: ${escapeHtml(sample._serverReceivedUtc)}
                    </div>
            `;

            for (const signal of signals) {
                html += `
                    <div class="signal">
                        <div class="signal-name">${escapeHtml(signal.name)}</div>
                        <div class="signal-value">
                            ${escapeHtml(signal.formatted)}
                            <span class="raw">raw=${escapeHtml(signal.raw)}</span>
                        </div>
                    </div>
                `;
            }

            html += `</div>`;
        }

        content.innerHTML = html;
    } catch (err) {
        document.getElementById("status").textContent = "error: " + err;
    }
}

function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

loadLatest();
setInterval(loadLatest, 500);
</script>
</body>
</html>
""")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)