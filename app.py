"""
=============================================================
 Akiri Art Studio — Inquiry Backend
=============================================================
A minimal Flask server that:
  1. Serves the static site (index.html, product pages, assets).
  2. Receives inquiries from the contact form at POST /submit.
  3. Appends each inquiry as a new row to a Google Sheet
     via the gspread + oauth2client service-account flow.

-------------------------------------------------------------
 Setup checklist  (FULL details in README.md)
-------------------------------------------------------------
 1. Install dependencies:
        pip install -r requirements.txt

 2. Place your service-account credentials file next to this
    script and name it exactly:
        credentials.json

 3. In the CONFIG section below, paste your Google Sheet's
    full URL or its ID into SPREADSHEET_ID.

 4. In Google Sheets, click "Share" and add the service
    account's email address (found inside credentials.json
    under "client_email") as an Editor.

 5. Run:
        python app.py
    Then open http://127.0.0.1:5000 in your browser.
=============================================================
"""

import os
import json
from datetime import datetime, timezone

from flask import Flask, request, jsonify, send_from_directory, abort

import gspread
from oauth2client.service_account import ServiceAccountCredentials


# =============================================================
#                            CONFIG
# =============================================================

# ---- 1. Path to your service-account credentials file ------
#  Keep this file next to app.py. Do NOT commit it to git.
CREDENTIALS_PATH = "credentials.json"

# ---- 2. Your Google Sheet -----------------------------------
#  Paste either the full URL or just the spreadsheet ID below.
#  A URL looks like:
#    https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz1234567890ABCDEFG/edit#gid=0
#  The ID is the long string between /d/ and /edit:
#    1AbCdEfGhIjKlMnOpQrStUvWxYz1234567890ABCDEFG
SPREADSHEET_ID = "https://docs.google.com/spreadsheets/d/16znzF8y6_F-4LL3VvLmc_8BFW-gN5DvHEXRIrjwsq7I/edit?hl=en_GB&pli=1&gid=0#gid=0"

# ---- 3. Which tab (worksheet) inside the sheet to use -------
WORKSHEET_NAME = "Inquiries"

# ---- 4. Folder where index.html, sangu.html, etc. live ------
#  Default: the same folder as this app.py
SITE_DIR   = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(SITE_DIR, "assets")

# Google API scopes required by gspread
SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Header row written to a brand-new worksheet
HEADERS = [
    "Timestamp (UTC)",
    "Name",
    "Preferred Contact",
    "Handle / Number / Email",
    "Pieces of Interest",
    "Message",
]


# =============================================================
#                      GOOGLE SHEET HELPER
# =============================================================

def _extract_sheet_id(value: str) -> str:
    """Accept either a raw spreadsheet ID or a full Google Sheets URL."""
    value = (value or "").strip()
    if "docs.google.com" in value and "/d/" in value:
        # https://docs.google.com/spreadsheets/d/<ID>/edit...
        return value.split("/d/")[1].split("/")[0]
    return value


def get_worksheet():
    """Authorize with gspread and return the target worksheet,
    creating the tab (with headers) if it doesn't yet exist."""
    
    # --- RENDER CLOUD SECURITY PATCH ADDED HERE ---
    if 'GOOGLE_CREDENTIALS' in os.environ:
        creds_dict = json.loads(os.environ['GOOGLE_CREDENTIALS'])
        creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, SCOPES)
    else:
        if not os.path.exists(CREDENTIALS_PATH):
            raise FileNotFoundError(
                f"Couldn't find {CREDENTIALS_PATH}. "
                "Place your service account JSON next to app.py and name it credentials.json."
            )
        creds = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIALS_PATH, SCOPES)
    # ----------------------------------------------

    client = gspread.authorize(creds)

    sheet_id = _extract_sheet_id(SPREADSHEET_ID)
    if not sheet_id or sheet_id.startswith("PASTE_YOUR"):
        raise ValueError(
            "SPREADSHEET_ID is not set. Open app.py and paste your Google Sheet's "
            "URL or ID into the SPREADSHEET_ID variable."
        )

    spreadsheet = client.open_by_key(sheet_id)

    try:
        ws = spreadsheet.worksheet(WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=WORKSHEET_NAME, rows=1000, cols=len(HEADERS))
        ws.append_row(HEADERS, value_input_option="USER_ENTERED")

    # If the sheet is empty (no header row), seed it.
    if not ws.row_values(1):
        ws.append_row(HEADERS, value_input_option="USER_ENTERED")

    return ws


# =============================================================
#                            FLASK APP
# =============================================================

app = Flask(__name__, static_folder=None)


# ---------- Static file routes -------------------------------

@app.route("/")
def home():
    return send_from_directory(SITE_DIR, "index.html")


@app.route("/<path:filename>")
def page(filename):
    """Serves any HTML/CSS/JS sibling file (sangu.html, styles.css, etc.)."""
    full_path = os.path.join(SITE_DIR, filename)
    if not os.path.isfile(full_path):
        abort(404)
    return send_from_directory(SITE_DIR, filename)


@app.route("/assets/<path:filename>")
def assets(filename):
    """Serves images from the /assets folder."""
    return send_from_directory(ASSETS_DIR, filename)


# ---------- Form submission ----------------------------------

@app.route("/submit", methods=["POST"])
def submit():
    # Accept both multipart/form-data and application/x-www-form-urlencoded
    data = request.form

    name           = (data.get("name") or "").strip()
    contact_method = (data.get("contact_method") or "").strip()
    contact_handle = (data.get("contact_handle") or "").strip()
    pieces         = (data.get("pieces") or "").strip()
    message        = (data.get("message") or "").strip()

    # Minimal server-side validation
    if not name or not contact_handle:
        return jsonify(
            ok=False,
            message="Please include your name and a way for us to reach you."
        ), 400

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    row = [timestamp, name, contact_method, contact_handle, pieces, message]

    try:
        ws = get_worksheet()
        ws.append_row(row, value_input_option="USER_ENTERED")
    except Exception as exc:
        # Log full error to console so you can debug it.
        app.logger.exception("Failed to append row to Google Sheet")
        return jsonify(
            ok=False,
            message="We couldn't save your inquiry just now. Please try again, "
                    "or reach us on Instagram."
        ), 500

    return jsonify(
        ok=True,
        message="Thank you — your note is with us. We'll reply within 48 hours."
    )


# =============================================================
#                              MAIN
# =============================================================

if __name__ == "__main__":
    # debug=True is fine for local development. Turn it OFF before deploying.
    app.run(host="127.0.0.1", port=5000, debug=True)