
from flask import (
    Flask, request, jsonify, render_template_string,
    send_file, abort
)
from pathlib import Path
from threading import Lock
from datetime import datetime
from werkzeug.utils import secure_filename
import csv
import uuid
import re
import os

app = Flask(__name__)

# Storage directory
# For Render persistent disk, set DATA_DIR=/var/data
OUT = Path(os.environ.get("DATA_DIR", "/tmp/patient_data"))
OUT.mkdir(parents=True, exist_ok=True)

lock = Lock()

TARGET_SAMPLES = 12000

S = {
    "command_pending": False,
    "acquiring": False,
    "completed": False,
    "session_id": None,
    "filename": None,
    "patient": None,
    "received": 0,
    "message": "Enter patient details to begin."
}


PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>IntelliHeal - PPG Acquisition</title>

<style>
* {
    box-sizing: border-box;
}

body {
    font-family: Arial, sans-serif;
    background: #f1f5f9;
    color: #172033;
    margin: 0;
}

header {
    background: #102a43;
    color: white;
    padding: 22px 7%;
}

header h1 {
    margin: 0 0 6px;
}

main {
    max-width: 1050px;
    margin: 28px auto;
    padding: 0 16px;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
}

.card {
    background: white;
    padding: 24px;
    border-radius: 14px;
    box-shadow: 0 4px 18px #0001;
}

label {
    display: block;
    margin: 14px 0 6px;
    font-weight: bold;
    font-size: 14px;
}

input, select {
    width: 100%;
    padding: 11px;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    font-size: 15px;
}

button, .download-btn {
    display: inline-block;
    width: 100%;
    padding: 13px;
    margin-top: 18px;
    background: #087e67;
    color: white;
    border: 0;
    border-radius: 8px;
    font-weight: bold;
    text-align: center;
    text-decoration: none;
    cursor: pointer;
}

button:disabled {
    background: #94a3b8;
    cursor: not-allowed;
}

.status {
    padding: 13px;
    background: #e8f5f1;
    border-radius: 8px;
    color: #075e50;
    overflow-wrap: anywhere;
}

.big {
    font-size: 28px;
    font-weight: bold;
    margin: 8px 0 18px;
}

.bar {
    height: 10px;
    background: #e2e8f0;
    border-radius: 9px;
    overflow: hidden;
}

.fill {
    height: 100%;
    width: 0;
    background: #087e67;
    transition: width .3s;
}

small {
    color: #64748b;
    overflow-wrap: anywhere;
}

.record-item {
    padding: 14px 0;
    border-bottom: 1px solid #e2e8f0;
}

.record-name {
    font-weight: bold;
    font-size: 14px;
    overflow-wrap: anywhere;
}

.record-item .download-btn {
    margin-top: 10px;
}

.download-section {
    margin-top: 22px;
    padding-top: 12px;
    border-top: 1px solid #e2e8f0;
}

@media(max-width:650px) {
    main {
        grid-template-columns: 1fr;
        margin: 16px auto;
    }
}
</style>
</head>

<body>

<header>
    <h1>IntelliHeal</h1>
    <div>Wireless PPG Patient Data Acquisition</div>
</header>

<main>

<section class="card">

    <h2>Patient Information</h2>

    <form id="form">

        <label for="name">Patient name</label>
        <input id="name" type="text"
               required maxlength="100"
               placeholder="Enter patient name">

        <label for="age">Age</label>
        <input id="age" type="number"
               min="1" max="120"
               required placeholder="Enter age">

        <label for="gender">Gender</label>
        <select id="gender" required>
            <option value="">Select</option>
            <option value="Male">Male</option>
            <option value="Female">Female</option>
            <option value="Other">Other</option>
            <option value="Prefer not to say">
                Prefer not to say
            </option>
        </select>

        <label for="hand">Measurement hand</label>
        <select id="hand" required>
            <option value="">Select</option>
            <option value="Left">Left</option>
            <option value="Right">Right</option>
        </select>

        <button id="start" type="submit">
            START ACQUISITION
        </button>

    </form>

</section>


<section class="card">

    <h2>Acquisition Monitor</h2>

    <div class="status" id="message">
        Enter patient details to begin.
    </div>

    <p><small>Samples received</small></p>

    <div class="big" id="count">
        0 / 12,000
    </div>

    <div class="bar">
        <div class="fill" id="fill"></div>
    </div>

    <p class="big" id="percent">0%</p>

    <p>
        Sampling rate: nominal 200 Hz<br>
        Duration: approximately 60 seconds<br>
        Channels: 3 analog sensors
    </p>

    <small id="file"></small>

    <div id="currentDownload"></div>

</section>


<section class="card" style="grid-column: 1 / -1;">

    <h2>Patient CSV Recordings</h2>

    <p>
        Download individual patient PPG recordings.
    </p>

    <div id="recordingsList">
        Loading recordings...
    </div>

</section>

</main>


<script>

const form = document.getElementById("form");
const btn = document.getElementById("start");

const messageEl = document.getElementById("message");
const countEl = document.getElementById("count");
const percentEl = document.getElementById("percent");
const fillEl = document.getElementById("fill");
const fileEl = document.getElementById("file");

const currentDownload =
    document.getElementById("currentDownload");

const recordingsList =
    document.getElementById("recordingsList");


function createDownloadLink(filename, label) {

    const link = document.createElement("a");

    link.href = "/download/" + encodeURIComponent(filename);

    link.textContent = label;

    link.download = filename;

    link.className = "download-btn";

    return link;
}


// Start patient acquisition

form.addEventListener("submit", async (e) => {

    e.preventDefault();

    const patient = {

        name: document.getElementById("name").value.trim(),

        age: document.getElementById("age").value,

        gender: document.getElementById("gender").value,

        hand: document.getElementById("hand").value

    };

    if (
        !patient.name ||
        !patient.age ||
        !patient.gender ||
        !patient.hand
    ) {
        messageEl.textContent =
            "Please enter all patient details.";

        return;
    }

    const ageNumber = Number(patient.age);

    if (
        !Number.isInteger(ageNumber) ||
        ageNumber < 1 ||
        ageNumber > 120
    ) {
        messageEl.textContent =
            "Enter a valid age between 1 and 120.";

        return;
    }

    btn.disabled = true;

    btn.textContent = "Sending start command...";

    messageEl.textContent =
        "Submitting patient information...";

    try {

        const response = await fetch("/start", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify(patient)

        });

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                data.error || "Unable to start acquisition."
            );

        }

        messageEl.textContent =
            "Start command queued. Waiting for ESP32.";

        await refresh();

    } catch (err) {

        messageEl.textContent = err.message;

        btn.disabled = false;

        btn.textContent = "START ACQUISITION";

    }

});


// Current patient download button

function updateCurrentDownload(d) {

    currentDownload.replaceChildren();

    if (!d.filename) {
        return;
    }

    const section = document.createElement("div");

    section.className = "download-section";

    const heading = document.createElement("h3");

    heading.textContent = d.completed
        ? "Acquisition Completed"
        : "Patient CSV Download";

    section.appendChild(heading);

    const description = document.createElement("p");

    description.textContent = d.completed
        ? "Your patient recording is ready."
        : "You can download the currently recorded samples.";

    section.appendChild(description);

    const label = d.completed
        ? "DOWNLOAD COMPLETED CSV"
        : "DOWNLOAD LIVE CSV";

    section.appendChild(
        createDownloadLink(d.filename, label)
    );

    currentDownload.appendChild(section);

}


// Patient recording history

async function loadRecordings() {

    try {

        const response = await fetch("/recordings");

        if (!response.ok) {
            throw new Error("Unable to load recordings");
        }

        const data = await response.json();

        recordingsList.replaceChildren();

        if (!data.files || data.files.length === 0) {

            recordingsList.textContent =
                "No patient recordings available.";

            return;
        }

        data.files.forEach(file => {

            const item = document.createElement("div");

            item.className = "record-item";

            const name = document.createElement("div");

            name.className = "record-name";

            name.textContent = file.filename;

            item.appendChild(name);

            const details = document.createElement("small");

            details.textContent =
                "Size: " + file.size_kb + " KB";

            item.appendChild(details);

            item.appendChild(
                createDownloadLink(
                    file.filename,
                    "DOWNLOAD CSV"
                )
            );

            recordingsList.appendChild(item);

        });

    } catch (err) {

        recordingsList.textContent =
            "Unable to load patient recordings.";

    }

}


// Acquisition status

async function refresh() {

    try {

        const response = await fetch("/status", {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error("Status request failed");
        }

        const d = await response.json();

        messageEl.textContent = d.message;

        countEl.textContent =
            Number(d.received).toLocaleString()
            + " / 12,000";

        const progress = Math.min(
            100,
            (d.received / 12000) * 100
        );

        percentEl.textContent =
            progress.toFixed(1) + "%";

        fillEl.style.width = progress + "%";

        fileEl.textContent = d.filename
            ? "CSV: " + d.filename
            : "";

        updateCurrentDownload(d);

        if (d.acquiring || d.command_pending) {

            btn.disabled = true;

            btn.textContent =
                "ACQUISITION IN PROGRESS";

        } else {

            btn.disabled = false;

            btn.textContent = d.completed
                ? "START NEW ACQUISITION"
                : "START ACQUISITION";

        }

    } catch (err) {

        messageEl.textContent =
            "Unable to retrieve acquisition status.";

    }

}


// Refresh patient list periodically

setInterval(refresh, 1000);

setInterval(loadRecordings, 5000);

refresh();

loadRecordings();

</script>

</body>
</html>
"""


# Main dashboard

@app.get("/")
def home():
    return render_template_string(PAGE)


# Start acquisition

@app.post("/start")
def start():

    p = request.get_json(silent=True) or {}

    name = str(p.get("name", "")).strip()

    gender = str(p.get("gender", "")).strip()

    hand = str(p.get("hand", "")).strip()

    try:
        age = int(p.get("age"))
    except (TypeError, ValueError):
        return jsonify(error="Enter a valid age."), 400

    if (
        not name
        or len(name) > 100
        or not 1 <= age <= 120
        or gender not in (
            "Male",
            "Female",
            "Other",
            "Prefer not to say"
        )
        or hand not in ("Left", "Right")
    ):
        return jsonify(
            error="Complete all patient fields correctly."
        ), 400

    with lock:

        if S["acquiring"] or S["command_pending"]:
            return jsonify(
                error="An acquisition is already running."
            ), 409

        session_id = str(uuid.uuid4())

        safe_name = secure_filename(name) or "patient"

        filename = (
            f"{safe_name}_{datetime.now():%Y%m%d_%H%M%S}_"
            f"{session_id[:8]}.csv"
        )

        try:

            with (OUT / filename).open(
                "w",
                newline="",
                encoding="utf-8"
            ) as f:

                writer = csv.writer(f)

                writer.writerow([
                    "Sensor1",
                    "Sensor2",
                    "Sensor3"
                ])

        except OSError:

            app.logger.exception(
                "Could not create patient CSV file"
            )

            return jsonify(
                error="Could not create the data file."
            ), 500

        S.update({

            "command_pending": True,

            "acquiring": False,

            "completed": False,

            "session_id": session_id,

            "filename": filename,

            "patient": {
                "name": name,
                "age": age,
                "gender": gender,
                "hand": hand
            },

            "received": 0,

            "message":
                "Start command queued. Waiting for ESP32."

        })

    return jsonify(ok=True, session_id=session_id)


# ESP32 checks for START command

@app.get("/command")
def command():

    with lock:

        if S["command_pending"]:

            return jsonify(
                command="START",
                session_id=S["session_id"]
            )

    return jsonify(command="IDLE")


# ESP32 acknowledges start command

@app.post("/ack")
def ack():

    p = request.get_json(silent=True) or {}

    with lock:

        if (
            p.get("session_id") != S["session_id"]
            or not S["command_pending"]
        ):

            return jsonify(
                error="Invalid start acknowledgement"
            ), 409

        S["command_pending"] = False

        S["acquiring"] = True

        S["message"] = (
            "ESP32 started. Receiving sensor data."
        )

    return jsonify(ok=True)


# Receive sensor data

@app.post("/data")
def data():

    p = request.get_json(silent=True) or {}

    rows = p.get("samples")

    if not isinstance(rows, list) or not rows:

        return jsonify(error="Empty batch"), 400

    clean = []

    try:

        for row in rows:

            if not isinstance(row, list) or len(row) != 3:
                raise ValueError(
                    "Each sample must contain exactly 3 values"
                )

            values = [int(x) for x in row]

            if any(value < 0 or value > 4095 for value in values):
                raise ValueError("Invalid sensor value")

            clean.append(values)

    except (TypeError, ValueError):

        return jsonify(error="Invalid sensor batch"), 400

    with lock:

        if (
            p.get("session_id") != S["session_id"]
            or not S["acquiring"]
            or not S["filename"]
        ):

            return jsonify(
                error="No matching active session"
            ), 409

        if S["received"] + len(clean) > TARGET_SAMPLES:

            return jsonify(
                error="Sample limit exceeded"
            ), 400

        try:

            with (OUT / S["filename"]).open(
                "a",
                newline="",
                encoding="utf-8"
            ) as f:

                csv.writer(f).writerows(clean)

        except OSError:

            app.logger.exception(
                "Could not append sensor data"
            )

            return jsonify(
                error="Could not save sensor data."
            ), 500

        S["received"] += len(clean)

        S["message"] = (
            "Receiving data wirelessly from ESP32."
        )

    return jsonify(
        ok=True,
        received=len(clean)
    )


# Acquisition completion

@app.post("/complete")
def complete():

    p = request.get_json(silent=True) or {}

    try:

        failed_batches = int(
            p.get("failed_batches", 0)
        )

        if failed_batches < 0:
            raise ValueError

    except (TypeError, ValueError):

        return jsonify(
            error="Invalid failed_batches value"
        ), 400

    with lock:

        if p.get("session_id") != S["session_id"]:

            return jsonify(
                error="Session mismatch"
            ), 409

        S["acquiring"] = False

        S["command_pending"] = False

        S["completed"] = True

        received = S["received"]

        if (
            received == TARGET_SAMPLES
            and failed_batches == 0
        ):

            S["message"] = (
                "Acquisition completed. "
                "All 12,000 samples received."
            )

        else:

            S["message"] = (
                f"Acquisition ended. Received "
                f"{received} of {TARGET_SAMPLES} samples. "
                f"Failed batches: {failed_batches}. "
                "Verify data before analysis."
            )

    return jsonify(ok=True)


# Current acquisition status

@app.get("/status")
def status():

    with lock:

        return jsonify(

            command_pending=S["command_pending"],

            acquiring=S["acquiring"],

            completed=S["completed"],

            received=S["received"],

            filename=S["filename"],

            message=S["message"],

            patient=S["patient"]

        )


# Download individual patient CSV
# Works during acquisition and after completion.

@app.get("/download/<filename>")
def download_csv(filename):

    if (
        filename != Path(filename).name
        or not re.fullmatch(
            r"[A-Za-z0-9_.-]+\\.csv",
            filename
        )
    ):
        abort(404)

    file_path = OUT / filename

    if not file_path.is_file():
        abort(404)

    return send_file(

        file_path,

        mimetype="text/csv",

        as_attachment=True,

        download_name=filename,

        max_age=0

    )


# List all patient recordings

@app.get("/recordings")
def recordings():

    files = []

    for file_path in sorted(
        OUT.glob("*.csv"),
        key=lambda f: f.stat().st_mtime,
        reverse=True
    ):

        if not file_path.is_file():
            continue

        files.append({

            "filename": file_path.name,

            "size_kb": round(
                file_path.stat().st_size / 1024,
                2
            )

        })

    return jsonify(files=files)


# Run locally

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        threaded=True
    )
