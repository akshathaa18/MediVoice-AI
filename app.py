
import os
import re
import sqlite3
import difflib
import datetime as dt
import tempfile
import threading

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from faster_whisper import WhisperModel


# ------------------------------------------------
# CONFIGURATION
# ------------------------------------------------

DB = os.getenv("DB_PATH", "pharmacy.db")

app = FastAPI(title="MediVoice AI")

WHISPER_MODEL_SIZE = "small"
MAX_AUDIO_BYTES = 20 * 1024 * 1024

_whisper_model = None
_whisper_lock = threading.Lock()


# ------------------------------------------------
# MEDICINE DATABASE SEED
# ------------------------------------------------

SEED = {
    "Paracetamol": (120, 2.0, 400),
    "Amoxicillin": (8, 9.5, 20),
    "Cetirizine": (60, 3.0, 25),
    "Metformin": (200, 1.8, 300),
    "Pantoprazole": (45, 6.0, 90),
    "Azithromycin": (30, 18.0, 15),
}


# ------------------------------------------------
# MEDICINE NAME ALIASES
# ------------------------------------------------

ALIASES = {
    "paracetamol": "Paracetamol",
    "paracetmol": "Paracetamol",
    "paracetmal": "Paracetamol",
    "paracitamol": "Paracetamol",
    "paracetemol": "Paracetamol",
    "parasetamol": "Paracetamol",
    "dolo": "Paracetamol",
    "पैरासिटामोल": "Paracetamol",
    "பாராசிட்டமால்": "Paracetamol",
    "పారాసిటమాల్": "Paracetamol",
    "ಪ್ಯಾರಾಸಿಟಮಾಲ್": "Paracetamol",

    "cetirizine": "Cetirizine",
    "cetrizine": "Cetirizine",
    "cetrizen": "Cetirizine",
    "cetrazine": "Cetirizine",
    "cetirizin": "Cetirizine",
    "setirizine": "Cetirizine",
    "cetirizene": "Cetirizine",
    "सेटिरिज़िन": "Cetirizine",
    "செடிரிசின்": "Cetirizine",
    "సెటిరిజిన్": "Cetirizine",
    "ಸೆಟಿರಿಜಿನ್": "Cetirizine",

    "amoxicillin": "Amoxicillin",
    "amoxycillin": "Amoxicillin",
    "amoxilin": "Amoxicillin",

    "metformin": "Metformin",
    "metformine": "Metformin",

    "pantoprazole": "Pantoprazole",
    "pantaprazole": "Pantoprazole",

    "azithromycin": "Azithromycin",
    "azithromicin": "Azithromycin",
}


# ------------------------------------------------
# SPOKEN NUMBER WORDS
# ------------------------------------------------

NUMBER_WORDS = {
    # English
    "one": 1,
    "won": 1,
    "two": 2,
    "too": 2,
    "three": 3,
    "four": 4,
    "for": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "ate": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,

    # Hindi
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
    "पाँच": 5,
    "छह": 6,
    "सात": 7,
    "आठ": 8,
    "नौ": 9,
    "दस": 10,
    "ग्यारह": 11,
    "बारह": 12,

    # Kannada
    "ಒಂದು": 1,
    "ಎರಡು": 2,
    "ಮೂರು": 3,
    "ನಾಲ್ಕು": 4,
    "ಐದು": 5,
    "ಆರು": 6,
    "ಏಳು": 7,
    "ಎಂಟು": 8,
    "ಒಂಬತ್ತು": 9,
    "ಹತ್ತು": 10,

    # Tamil
    "ஒன்று": 1,
    "இரண்டு": 2,
    "மூன்று": 3,
    "நான்கு": 4,
    "ஐந்து": 5,
    "ஆறு": 6,
    "ஏழு": 7,
    "எட்டு": 8,
    "ஒன்பது": 9,
    "பத்து": 10,

    # Telugu
    "ఒకటి": 1,
    "రెండు": 2,
    "మూడు": 3,
    "నాలుగు": 4,
    "ఐదు": 5,
    "ఆరు": 6,
    "ఏడు": 7,
    "ఎనిమిది": 8,
    "తొమ్మిది": 9,
    "పది": 10,
}


LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "kn": "Kannada",
    "ta": "Tamil",
    "te": "Telugu",
}


# ------------------------------------------------
# BILL STATE
# ------------------------------------------------

cart = []
bill_open = False


class Command(BaseModel):
    text: str
    lang: str = "en-IN"


# ------------------------------------------------
# DATABASE
# ------------------------------------------------

def db():
    connection = sqlite3.connect(DB)
    connection.row_factory = sqlite3.Row
    return connection


def init():
    connection = db()

    connection.executescript("""
    CREATE TABLE IF NOT EXISTS meds(
        name TEXT PRIMARY KEY,
        qty INTEGER NOT NULL,
        price REAL NOT NULL,
        expiry TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS bills(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_no TEXT UNIQUE,
        created_at TEXT NOT NULL,
        total REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS bill_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL,
        medicine TEXT NOT NULL,
        qty INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        line_total REAL NOT NULL,
        FOREIGN KEY(bill_id) REFERENCES bills(id)
    );
    """)

    if not connection.execute(
        "SELECT 1 FROM meds LIMIT 1"
    ).fetchone():

        for name, (qty, price, days) in SEED.items():
            expiry = (
                dt.date.today() +
                dt.timedelta(days=days)
            ).isoformat()

            connection.execute(
                "INSERT INTO meds VALUES(?,?,?,?)",
                (name, qty, price, expiry)
            )

    connection.commit()
    connection.close()


init()


# ------------------------------------------------
# WHISPER MODEL
# ------------------------------------------------

def get_whisper_model():
    global _whisper_model

    if _whisper_model is None:
        with _whisper_lock:
            if _whisper_model is None:
                _whisper_model = WhisperModel(
                    WHISPER_MODEL_SIZE,
                    device="cpu",
                    compute_type="int8"
                )

    return _whisper_model


def transcribe_file(file_path):
    model = get_whisper_model()

    segments, info = model.transcribe(
        file_path,
        language=None,
        task="transcribe",
        beam_size=5,
        vad_filter=True,
        vad_parameters={
            "min_silence_duration_ms": 500
        },
        condition_on_previous_text=False,
        initial_prompt=(
            "MediVoice pharmacy billing assistant. "
            "Medicine names: Paracetamol, Cetirizine, "
            "Amoxicillin, Metformin, Pantoprazole, "
            "Azithromycin. "
            "Commands: add bill, start bill, add medicine, "
            "show bill, display my bill, bill total, "
            "generate bill, confirm bill, cancel bill."
        )
    )

    # IMPORTANT:
    # Whisper returns a generator.
    # Iterate over it to complete transcription.

    parts = []

    for segment in segments:
        spoken_text = segment.text.strip()

        if spoken_text:
            parts.append(spoken_text)

    final_text = " ".join(parts).strip()

    return {
        "text": final_text,
        "language": info.language,
        "language_name": LANGUAGE_NAMES.get(
            info.language,
            info.language
        ),
        "language_probability": round(
            float(info.language_probability), 3
        )
    }


# ------------------------------------------------
# AUDIO TRANSCRIPTION API
# ------------------------------------------------

@app.post("/api/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):

    audio_data = await file.read()

    if not audio_data:
        raise HTTPException(
            status_code=400,
            detail="The audio recording is empty."
        )

    if len(audio_data) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Audio file is too large. Please record a shorter command."
        )

    suffix = ".webm"

    if file.filename:
        extension = os.path.splitext(file.filename)[1].lower()

        if extension in [".wav", ".mp3", ".m4a", ".ogg", ".webm"]:
            suffix = extension

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix
        ) as temp_file:

            temp_file.write(audio_data)
            temp_path = temp_file.name

        result = await run_in_threadpool(
            transcribe_file,
            temp_path
        )

        if not result["text"]:
            return {
                "text": "",
                "language": result["language"],
                "language_name": result["language_name"],
                "message": "No speech detected. Please try again."
            }

        return result

    except Exception as error:
        print("WHISPER ERROR:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Audio transcription failed. Please try again."
        )

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


# ------------------------------------------------
# TEXT NORMALIZATION
# ------------------------------------------------

def normalize(text):
    text = text.lower().strip()

    # Preserve Kannada, Hindi, Tamil and Telugu characters.
    text = re.sub(
        r"[^\w\s]",
        " ",
        text,
        flags=re.UNICODE
    )

    return re.sub(r"\s+", " ", text).strip()


# ------------------------------------------------
# MEDICINE RECOGNITION
# ------------------------------------------------

def find_med(text):
    words = normalize(text).split()

    # Exact aliases, checking longer phrases first.
    for size in range(min(3, len(words)), 0, -1):
        for start in range(len(words) - size + 1):

            phrase = " ".join(
                words[start:start + size]
            )

            if phrase in ALIASES:
                return ALIASES[phrase]

    # Fuzzy matching for English pronunciation variations.
    choices = [
        alias for alias in ALIASES
        if re.search(r"[a-z]", alias)
    ]

    for word in words:

        if len(word) < 4:
            continue

        if not re.search(r"[a-z]", word):
            continue

        matches = difflib.get_close_matches(
            word,
            choices,
            n=1,
            cutoff=0.78
        )

        if matches:
            return ALIASES[matches[0]]

    return None


# ------------------------------------------------
# QUANTITY RECOGNITION
# ------------------------------------------------

def find_qty(text):
    normalized = normalize(text)

    # First look for digits.
    numbers = re.findall(r"\b\d+\b", normalized)

    if numbers:
        try:
            return int(numbers[0])
        except ValueError:
            pass

    # Then check spoken number words.
    for word in normalized.split():

        if word in NUMBER_WORDS:
            return NUMBER_WORDS[word]

    return 1


# ------------------------------------------------
# BILL HELPERS
# ------------------------------------------------

def total():
    return round(
        sum(
            item["qty"] * item["price"]
            for item in cart
        ),
        2
    )


def cart_response():
    return {
        "cart": cart,
        "total": total(),
        "bill_open": bill_open
    }


def get_latest_invoice():
    connection = db()

    row = connection.execute(
        "SELECT invoice_no, created_at, total "
        "FROM bills ORDER BY id DESC LIMIT 1"
    ).fetchone()

    connection.close()

    return dict(row) if row else None


# ------------------------------------------------
# HOME
# ------------------------------------------------

@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "whisper_installed": True,
        "model": WHISPER_MODEL_SIZE
    }


# ------------------------------------------------
# INVENTORY API
# ------------------------------------------------

@app.get("/api/inventory")
def inventory():
    connection = db()

    rows = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM meds ORDER BY name"
        ).fetchall()
    ]

    today = dt.date.today()

    for row in rows:
        row["days_left"] = (
            dt.date.fromisoformat(row["expiry"]) - today
        ).days

    connection.close()

    return {
        "medicines": rows,
        **cart_response()
    }


# ------------------------------------------------
# INVOICE LIST API
# ------------------------------------------------

@app.get("/api/bills")
def bills():
    connection = db()

    rows = [
        dict(row)
        for row in connection.execute(
            "SELECT invoice_no, created_at, total "
            "FROM bills ORDER BY id DESC LIMIT 30"
        ).fetchall()
    ]

    connection.close()

    return {"bills": rows}


# ------------------------------------------------
# INVOICE DETAILS API
# ------------------------------------------------

@app.get("/api/bills/{invoice_no}")
def bill_detail(invoice_no: str):
    connection = db()

    row = connection.execute(
        "SELECT * FROM bills WHERE invoice_no=?",
        (invoice_no,)
    ).fetchone()

    if not row:
        connection.close()
        return {"error": "Invoice not found"}

    items = [
        dict(item)
        for item in connection.execute(
            "SELECT medicine, qty, unit_price, line_total "
            "FROM bill_items WHERE bill_id=?",
            (row["id"],)
        ).fetchall()
    ]

    connection.close()

    return {
        "invoice_no": row["invoice_no"],
        "created_at": row["created_at"],
        "total": row["total"],
        "items": items
    }


# ------------------------------------------------
# COMMAND API
# ------------------------------------------------

@app.post("/api/command")
def command(cmd: Command):
    global cart, bill_open

    original_text = cmd.text.strip()
    text = normalize(original_text)

    if not text:
        return {
            "reply": "Please say a command.",
            "error": True
        }

    # --------------------------------------------
    # START NEW BILL
    # --------------------------------------------

    start_phrases = [
        "add bill",
        "new bill",
        "start bill",
        "start a bill",
        "create bill",
        "open bill",
        "begin bill"
    ]

    if any(phrase in text for phrase in start_phrases):

        if bill_open and cart:
            return {
                "intent": "start_bill",
                "reply": (
                    "A bill is already open. "
                    "Finish or cancel it first."
                ),
                "error": True
            }

        cart = []
        bill_open = True

        return {
            "intent": "start_bill",
            "reply": (
                "New bill started. "
                "Tell me the medicine and quantity."
            ),
            **cart_response()
        }

    # --------------------------------------------
    # CANCEL BILL
    # --------------------------------------------

    cancel_phrases = [
        "cancel bill",
        "discard bill",
        "clear bill",
        "delete current bill"
    ]

    if any(phrase in text for phrase in cancel_phrases):

        cart = []
        bill_open = False

        return {
            "intent": "cancel_bill",
            "reply": "Bill cancelled. No stock was changed.",
            **cart_response()
        }

    # --------------------------------------------
    # SHOW CURRENT BILL
    # --------------------------------------------

    show_phrases = [
        "show bill",
        "show my bill",
        "display bill",
        "display my bill",
        "bill status",
        "current bill",
        "show current bill",
        "show cart",
        "bill details",
        "my bill",
        "read my bill",
        "read the bill",
        "what is in my bill",
        "what is in the bill",
        "whats in my bill",
        "tell me the total",
        "bill total",
        "what is the total",
        "how much is the bill"
    ]

    if any(phrase in text for phrase in show_phrases):

        if not bill_open:
            return {
                "intent": "show_bill",
                "reply": "No bill is open. Say add bill first."
            }

        if not cart:
            return {
                "intent": "show_bill",
                "reply": (
                    "Your bill is empty. "
                    "Tell me which medicine to add."
                ),
                **cart_response()
            }

        lines = ", ".join(
            f"{item['name']} quantity {item['qty']}"
            for item in cart
        )

        return {
            "intent": "show_bill",
            "reply": (
                f"Current bill: {lines}. "
                f"Total {total():.2f} rupees."
            ),
            **cart_response()
        }

    # --------------------------------------------
    # FIND MEDICINE
    # --------------------------------------------

    med = find_med(text)

    # --------------------------------------------
    # STOCK QUERY
    # --------------------------------------------

    if any(word in text for word in [
        "stock",
        "inventory",
        "available",
        "how many"
    ]):

        if not med:
            return {
                "reply": "Please say the medicine name.",
                "error": True
            }

        connection = db()

        row = connection.execute(
            "SELECT qty, price FROM meds WHERE name=?",
            (med,)
        ).fetchone()

        connection.close()

        if not row:
            return {
                "reply": "Medicine not found.",
                "error": True
            }

        return {
            "intent": "stock",
            "reply": (
                f"{med}: {row['qty']} units available. "
                f"Price {row['price']} rupees each."
            )
        }

    # --------------------------------------------
    # RESTOCK
    # --------------------------------------------

    if any(word in text for word in [
        "restock",
        "add stock",
        "stock in"
    ]):

        if not med:
            return {
                "reply": "Say restock quantity and medicine name.",
                "error": True
            }

        qty = find_qty(text)

        if qty < 1 or qty > 1000:
            return {
                "reply": "Quantity must be between 1 and 1000.",
                "error": True
            }

        connection = db()

        connection.execute(
            "UPDATE meds SET qty=qty+? WHERE name=?",
            (qty, med)
        )

        connection.commit()
        connection.close()

        return {
            "intent": "restock",
            "reply": f"Restocked {qty} {med}."
        }

    # --------------------------------------------
    # CONFIRM BILL
    # Explicit confirmation is required.
    # --------------------------------------------

    confirm_phrases = [
        "confirm bill",
        "save bill",
        "yes confirm",
        "confirm invoice",
        "confirm this bill"
    ]

    if any(phrase in text for phrase in confirm_phrases):

        if not bill_open or not cart:
            return {
                "reply": "There is no bill to confirm.",
                "error": True
            }

        connection = db()

        try:
            connection.execute("BEGIN IMMEDIATE")

            for item in cart:

                row = connection.execute(
                    "SELECT qty FROM meds WHERE name=?",
                    (item["name"],)
                ).fetchone()

                if not row or row["qty"] < item["qty"]:

                    connection.rollback()

                    return {
                        "reply": (
                            f"Not enough stock for {item['name']}. "
                            "The invoice was not saved."
                        ),
                        "error": True
                    }

            for item in cart:

                connection.execute(
                    "UPDATE meds SET qty=qty-? WHERE name=?",
                    (item["qty"], item["name"])
                )

            created = dt.datetime.now().isoformat(
                timespec="seconds"
            )

            invoice = "MV-" + dt.datetime.now().strftime(
                "%Y%m%d-%H%M%S-%f"
            )

            bill_total = total()

            cursor = connection.execute(
                "INSERT INTO bills(invoice_no,created_at,total) "
                "VALUES(?,?,?)",
                (invoice, created, bill_total)
            )

            bill_id = cursor.lastrowid

            for item in cart:

                line_total = round(
                    item["qty"] * item["price"],
                    2
                )

                connection.execute(
                    "INSERT INTO bill_items "
                    "(bill_id,medicine,qty,unit_price,line_total) "
                    "VALUES(?,?,?,?,?)",
                    (
                        bill_id,
                        item["name"],
                        item["qty"],
                        item["price"],
                        line_total
                    )
                )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

        saved_total = bill_total

        cart = []
        bill_open = False

        return {
            "intent": "confirm_bill",
            "reply": (
                "Bill confirmed and invoice generated. "
                f"Invoice number {invoice}. "
                f"Total {saved_total:.2f} rupees."
            ),
            "invoice_no": invoice,
            "total": saved_total
        }

    # --------------------------------------------
    # GENERATE / PREVIEW BILL
    # --------------------------------------------

    generate_phrases = [
        "generate bill",
        "finish bill",
        "checkout",
        "calculate bill",
        "make bill",
        "prepare bill",
        "generate my bill"
    ]

    if any(phrase in text for phrase in generate_phrases):

        if bill_open and cart:
            return {
                "intent": "generate_bill",
                "reply": (
                    f"Your draft total is {total():.2f} rupees. "
                    "Please say confirm bill to save the invoice."
                ),
                **cart_response(),
                "needs_confirmation": True
            }

        latest = get_latest_invoice()

        if latest:
            return {
                "intent": "generate_bill",
                "reply": (
                    f"Your latest invoice is {latest['invoice_no']}. "
                    f"Total {latest['total']:.2f} rupees."
                ),
                "invoice_no": latest["invoice_no"],
                "total": latest["total"]
            }

        return {
            "reply": "There is no bill to generate.",
            "error": True
        }

    # --------------------------------------------
    # EXPIRY ALERTS
    # --------------------------------------------

    if "expiry" in text or "expiring" in text:

        connection = db()

        limit = (
            dt.date.today() + dt.timedelta(days=30)
        ).isoformat()

        names = [
            row["name"]
            for row in connection.execute(
                "SELECT name FROM meds WHERE expiry<=? ORDER BY expiry",
                (limit,)
            )
        ]

        connection.close()

        return {
            "intent": "expiry",
            "reply": (
                "Expiring within 30 days: " +
                (", ".join(names) if names else "None")
            )
        }

    # --------------------------------------------
    # ADD MEDICINE TO CURRENT BILL
    # --------------------------------------------

    if med:

        if not bill_open:
            return {
                "intent": "add_item",
                "reply": "Say add bill first to start a new bill.",
                "error": True
            }

        qty = find_qty(text)

        if qty < 1 or qty > 1000:
            return {
                "reply": "Please say a valid quantity.",
                "error": True
            }

        connection = db()

        row = connection.execute(
            "SELECT qty, price FROM meds WHERE name=?",
            (med,)
        ).fetchone()

        connection.close()

        if not row:
            return {
                "reply": "Medicine not found.",
                "error": True
            }

        existing = next(
            (
                item for item in cart
                if item["name"] == med
            ),
            None
        )

        already = existing["qty"] if existing else 0

        if row["qty"] < already + qty:
            return {
                "reply": (
                    f"Only {row['qty']} units of {med} are available. "
                    "Bill was not changed."
                ),
                "error": True
            }

        if existing:
            existing["qty"] += qty

        else:
            cart.append({
                "name": med,
                "qty": qty,
                "price": row["price"]
            })

        return {
            "intent": "add_item",
            "reply": (
                f"Added {qty} {med} to your bill. "
                f"Current total {total():.2f} rupees."
            ),
            **cart_response()
        }

    # --------------------------------------------
    # UNKNOWN COMMAND
    # --------------------------------------------

    return {
        "intent": "unknown",
        "reply": (
            "Sorry, I did not understand. "
            "Try saying add bill, add six Paracetamol, "
            "add Cetirizine, show my bill, "
            "generate bill, or confirm bill."
        ),
        "error": True
    }
