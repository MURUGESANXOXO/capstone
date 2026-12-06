
from flask import Flask, request, jsonify, render_template_string
from pathlib import Path
from threading import Lock
from datetime import datetime
import csv
import uuid
import re

app = Flask(__name__)

OUT = Path("patient_data")
OUT.mkdir(exist_ok=True)

lock = Lock()

S = dict(
    command_pending=False,
    acquiring=False,
    completed=False,
    session_id=None,
    filename=None,
    patient=None,
    received=0,
    message="Enter patient details to begin."
)


PAGE = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">

<title>IntelliHeal PPG</title>

<style>
body {
    font-family: Arial;
    background: #f1f5f9;
    color: #172033;
    margin: 0;
}

header {
    background: #102a43;
    color: white;
    padding: 22px 7%;
}

main {
    max-width: 850px;
    margin: 28px auto;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 18px;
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
    box-sizing: border-box;
}

button {
    width: 100%;
    padding: 14px;
    margin-top: 22px;
    background: #087e67;
    color: white;
    border: 0;
    border-radius: 8px;
    font-weight: bold;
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
    transition: width 0.3s;
}

small {
    color: #64748b;
}

@media(max-width:650px) {
    main {
        grid-template-columns: 1fr;
        margin: 16px;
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

<label>Patient name</label>
<input id="name" type="text"
       required maxlength="100"
       placeholder="Enter patient name">

<label>Age</label>
<input id="age" type="number"
       min="1" max="120"
       required placeholder="Enter age">

<label>Gender</label>
<select id="gender" required>
    <option value="">Select</option>
    <option value="Male">Male</option>
    <option value="Female">Female</option>
    <option value="Other">Other</option>
    <option value="Prefer not to say">Prefer not to say</option>
</select>

<label>Measurement hand</label>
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

</section>
</main>


<script>

// Get HTML elements explicitly

const form = document.getElementById('form');

const btn = document.getElementById('start');

const nameInput = document.getElementById('name');

const ageInput = document.getElementById('age');

const genderInput = document.getElementById('gender');

const handInput = document.getElementById('hand');

const messageEl = document.getElementById('message');

const countEl = document.getElementById('count');

const percentEl = document.getElementById('percent');

const fillEl = document.getElementById('fill');

const fileEl = document.getElementById('file');


// Patient form submission

form.addEventListener('submit', async function(e) {

    e.preventDefault();

    // Read patient information

    const patient = {

        name: nameInput.value.trim(),

        age: ageInput.value,

        gender: genderInput.value,

        hand: handInput.value

    };


    // Validate all fields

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
            "Please enter a valid age between 1 and 120.";

        return;
    }


    btn.disabled = true;

    btn.textContent = "Sending start command...";

    messageEl.textContent =
        "Submitting patient information...";


    try {

        const response = await fetch('/start', {

            method: 'POST',

            headers: {
                'Content-Type': 'application/json'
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


    }

    catch(err) {

        messageEl.textContent = err.message;

        btn.disabled = false;

        btn.textContent = "START ACQUISITION";

    }

});


// Acquisition monitor refresh

async function refresh() {

    try {

        const response = await fetch('/status');

        if (!response.ok) {
            throw new Error("Status request failed");
        }

        const d = await response.json();


        messageEl.textContent = d.message;


        countEl.textContent =
            d.received.toLocaleString() + " / 12,000";


        const progress = Math.min(
            100,
            d.received / 12000 * 100
        );


        percentEl.textContent =
            progress.toFixed(1) + "%";


        fillEl.style.width =
            progress + "%";


        fileEl.textContent = d.filename
            ? "CSV: patient_data/" + d.filename
            : "";


        if (d.acquiring || d.command_pending) {

            btn.disabled = true;

            btn.textContent = "ACQUISITION IN PROGRESS";

        }

        else {

            btn.disabled = false;

            btn.textContent = d.completed
                ? "START NEW ACQUISITION"
                : "START ACQUISITION";

        }

    }

    catch(err) {

        messageEl.textContent =
            "Local server connection error";

    }

}


// Update monitor every second

setInterval(refresh, 1000);

refresh();

</script>

</body>
</html>
"""


@app.get("/")
def home():

    return render_template_string(PAGE)


# START ACQUISITION

@app.post("/start")
def start():

    p = request.get_json(silent=True) or {}

    name = str(p.get("name", "")).strip()

    gender = str(p.get("gender", "")).strip()

    hand = str(p.get("hand", "")).strip()

    try:

        age = int(p.get("age"))

    except (TypeError, ValueError):

        return jsonify(
            error="Enter a valid age."
        ), 400


    if (
        not name or
        len(name) > 100 or
        not 1 <= age <= 120 or
        gender not in (
            "Male",
            "Female",
            "Other",
            "Prefer not to say"
        ) or
        hand not in ("Left", "Right")
    ):

        return jsonify(
            error="Complete all patient fields correctly."
        ), 400


    with lock:

        if S["acquiring"] or S["command_pending"]:

            return jsonify(
                error="An acquisition is already running."
            ), 409


        sid = str(uuid.uuid4())

        safe = re.sub(
            r"[^A-Za-z0-9_-]+",
            "_",
            name
        ).strip("_") or "patient"


        filename = (
            f"{safe}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        )


        # Create CSV file

        with (OUT / filename).open(
            "w",
            newline="",
            encoding="utf-8"
        ) as f:

            csv.writer(f).writerow([
                "Sensor1",
                "Sensor2",
                "Sensor3"
            ])


        S.update(

            command_pending=True,

            acquiring=False,

            completed=False,

            session_id=sid,

            filename=filename,

            patient={
                "name": name,
                "age": age,
                "gender": gender,
                "hand": hand
            },

            received=0,

            message="Start command queued. Waiting for ESP32."

        )


    return jsonify(
        ok=True,
        session_id=sid
    )


# ESP32 COMMAND CHECK

@app.get("/command")
def command():

    with lock:

        if S["command_pending"]:

            return jsonify(
                command="START",
                session_id=S["session_id"]
            )


    return jsonify(command="IDLE")


# ESP32 ACKNOWLEDGEMENT

@app.post("/ack")
def ack():

    p = request.get_json(silent=True) or {}

    with lock:

        if (
            p.get("session_id") != S["session_id"] or
            not S["command_pending"]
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


# RECEIVE SENSOR DATA

@app.post("/data")
def data():

    p = request.get_json(silent=True) or {}

    rows = p.get("samples")


    if not isinstance(rows, list) or not rows:

        return jsonify(
            error="Empty batch"
        ), 400


    clean = []

    try:

        for row in rows:

            if not isinstance(row, list) or len(row) != 3:

                raise ValueError()


            vals = [int(x) for x in row]


            if any(x < 0 or x > 4095 for x in vals):

                raise ValueError()


            clean.append(vals)


    except (TypeError, ValueError):

        return jsonify(
            error="Invalid sensor batch"
        ), 400


    with lock:

        if (
            p.get("session_id") != S["session_id"] or
            not S["acquiring"]
        ):

            return jsonify(
                error="No matching active session"
            ), 409


        with (OUT / S["filename"]).open(
            "a",
            newline="",
            encoding="utf-8"
        ) as f:

            csv.writer(f).writerows(clean)


        S["received"] += len(clean)

        S["message"] = (
            "Receiving data wirelessly from ESP32."
        )


    return jsonify(
        ok=True,
        received=len(clean)
    )


# ACQUISITION COMPLETION

@app.post("/complete")
def complete():

    p = request.get_json(silent=True) or {}

    with lock:

        if p.get("session_id") != S["session_id"]:

            return jsonify(
                error="Session mismatch"
            ), 409


        S["acquiring"] = False

        S["command_pending"] = False

        S["completed"] = True

        n = S["received"]

        failed = int(p.get("failed_batches", 0))


        if n == 12000 and failed == 0:

            S["message"] = (
                "Acquisition completed. "
                "All 12,000 samples received."
            )

        else:

            S["message"] = (
                f"Acquisition ended. Received {n} "
                "of 12,000 samples. Verify data."
            )


    return jsonify(ok=True)


# LIVE STATUS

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


# RUN FLASK SERVER

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        threaded=True
    )
