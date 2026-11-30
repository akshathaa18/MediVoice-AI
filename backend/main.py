
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from database import get_connection
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from uuid import uuid4


app = FastAPI(
    title="MediVoice AI",
    description="Multilingual Pharmacy Management Assistant",
    version="1.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------- DATABASE HELPER ----------------

def execute_query(query, params=None):
    connection = None
    cursor = None

    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, params or ())
        return cursor.fetchall()

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Database error: {str(error)}"
        )

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ---------------- BILLING REQUEST MODELS ----------------

class BillingItem(BaseModel):
    medicine_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class BillingRequest(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    discount: Decimal = Field(default=Decimal("0"), ge=0)
    items: list[BillingItem] = Field(min_length=1)


# ---------------- HOME AND HEALTH ----------------

@app.get("/")
def home():
    return {
        "message": "MediVoice AI backend is running!",
        "database": "MySQL"
    }


@app.get("/api/health")
def health():
    result = execute_query("SELECT 1 AS connected")

    return {
        "status": "healthy",
        "application": "MediVoice AI",
        "database": "connected" if result else "unknown"
    }


# ---------------- DASHBOARD ----------------

@app.get("/api/dashboard")
def dashboard():

    medicines = execute_query(
        "SELECT COUNT(*) AS total FROM medicines"
    )[0]["total"]

    stock = execute_query(
        "SELECT COALESCE(SUM(quantity_remaining), 0) AS total "
        "FROM batches"
    )[0]["total"]

    low_stock = execute_query("""
        SELECT COUNT(*) AS total
        FROM (
            SELECT medicine_id
            FROM batches
            WHERE quantity_remaining > 0
            GROUP BY medicine_id
            HAVING SUM(quantity_remaining) <= 10
        ) AS low_items
    """)[0]["total"]

    expiring = execute_query("""
        SELECT COUNT(*) AS total
        FROM batches
        WHERE expiry_date BETWEEN CURDATE()
        AND DATE_ADD(CURDATE(), INTERVAL 30 DAY)
        AND quantity_remaining > 0
    """)[0]["total"]

    sales_today = execute_query("""
        SELECT COALESCE(SUM(final_amount), 0) AS total
        FROM sales
        WHERE DATE(sale_date) = CURDATE()
    """)[0]["total"]

    return {
        "total_medicines": medicines,
        "available_stock": stock,
        "low_stock_medicines": low_stock,
        "expiring_batches": expiring,
        "sales_today": sales_today
    }


# ---------------- MEDICINE SEARCH ----------------

@app.get("/api/medicines")
def search_medicines(
    q: str = Query(default="", max_length=100)
):
    return execute_query("""
        SELECT
            m.id,
            m.medicine_name,
            m.brand_name,
            m.composition,
            m.strength,
            m.dosage_form,
            mf.company_name AS manufacturer
        FROM medicines m
        LEFT JOIN manufacturers mf
            ON m.manufacturer_id = mf.id
        WHERE m.medicine_name LIKE %s
           OR m.brand_name LIKE %s
           OR m.composition LIKE %s
        ORDER BY m.medicine_name
        LIMIT 50
    """, (f"%{q}%", f"%{q}%", f"%{q}%"))


# ---------------- INVENTORY ----------------

@app.get("/api/inventory")
def inventory():
    return execute_query("""
        SELECT
            m.id AS medicine_id,
            m.medicine_name,
            m.brand_name,
            b.batch_number,
            b.quantity_remaining,
            b.mrp,
            b.expiry_date
        FROM batches b
        JOIN medicines m ON b.medicine_id = m.id
        ORDER BY m.medicine_name, b.expiry_date
    """)


# ---------------- EXPIRY ALERTS ----------------

@app.get("/api/expiry")
def expiry_alerts():
    return execute_query("""
        SELECT
            m.medicine_name,
            m.brand_name,
            b.batch_number,
            b.quantity_remaining,
            b.expiry_date,
            CASE
                WHEN b.expiry_date < CURDATE()
                    THEN 'Expired'
                ELSE 'Expiring Soon'
            END AS alert
        FROM batches b
        JOIN medicines m ON b.medicine_id = m.id
        WHERE b.expiry_date <=
            DATE_ADD(CURDATE(), INTERVAL 30 DAY)
        AND b.quantity_remaining > 0
        ORDER BY b.expiry_date
    """)


# ---------------- CREATE BILL ----------------

@app.post("/api/billing")
def create_bill(request: BillingRequest):

    connection = None
    cursor = None

    try:
        # Prevent duplicate medicine entries in one request.
        medicine_ids = [
            item.medicine_id for item in request.items
        ]

        if len(medicine_ids) != len(set(medicine_ids)):
            raise HTTPException(
                status_code=400,
                detail="Add each medicine only once per bill."
            )

        connection = get_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        # Validate optional customer.
        if request.customer_id is not None:
            cursor.execute(
                "SELECT id FROM customers WHERE id = %s",
                (request.customer_id,)
            )

            if not cursor.fetchone():
                raise HTTPException(
                    status_code=404,
                    detail="Customer not found."
                )

        # Find and lock available batches.
        allocations = []
        subtotal = Decimal("0.00")

        for item in request.items:

            cursor.execute("""
                SELECT
                    id,
                    batch_number,
                    quantity_remaining,
                    mrp,
                    expiry_date
                FROM batches
                WHERE medicine_id = %s
                  AND quantity_remaining > 0
                  AND expiry_date >= CURDATE()
                ORDER BY expiry_date ASC, id ASC
                FOR UPDATE
            """, (item.medicine_id,))

            batches = cursor.fetchall()

            available = sum(
                int(batch["quantity_remaining"])
                for batch in batches
            )

            if available < item.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Insufficient valid stock for medicine ID "
                        f"{item.medicine_id}. Available: {available}"
                    )
                )

            remaining = item.quantity

            for batch in batches:

                if remaining <= 0:
                    break

                take = min(
                    remaining,
                    int(batch["quantity_remaining"])
                )

                unit_price = Decimal(str(batch["mrp"]))

                line_total = (
                    unit_price * take
                ).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP
                )

                allocations.append({
                    "batch_id": batch["id"],
                    "batch_number": batch["batch_number"],
                    "medicine_id": item.medicine_id,
                    "quantity": take,
                    "unit_price": unit_price,
                    "line_total": line_total
                })

                subtotal += line_total
                remaining -= take

        subtotal = subtotal.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        discount = request.discount.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        if discount > subtotal:
            raise HTTPException(
                status_code=400,
                detail="Discount cannot exceed the bill subtotal."
            )

        final_amount = subtotal - discount

        # Generate a unique invoice number.
        invoice_number = (
            "MVA-"
            + datetime.now().strftime("%Y%m%d")
            + "-"
            + uuid4().hex[:8].upper()
        )

        sale_date = datetime.now()

        # Insert sale.
        cursor.execute("""
            INSERT INTO sales (
                customer_id,
                invoice_number,
                sale_date,
                total_amount,
                discount,
                final_amount
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            request.customer_id,
            invoice_number,
            sale_date,
            subtotal,
            discount,
            final_amount
        ))

        sale_id = cursor.lastrowid

        # Insert items, deduct stock and record movements.
        for allocation in allocations:

            cursor.execute("""
                INSERT INTO sale_items (
                    sale_id,
                    batch_id,
                    quantity,
                    unit_selling_price,
                    line_total
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                sale_id,
                allocation["batch_id"],
                allocation["quantity"],
                allocation["unit_price"],
                allocation["line_total"]
            ))

            cursor.execute("""
                UPDATE batches
                SET quantity_remaining =
                    quantity_remaining - %s
                WHERE id = %s
                  AND quantity_remaining >= %s
            """, (
                allocation["quantity"],
                allocation["batch_id"],
                allocation["quantity"]
            ))

            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409,
                    detail="Stock changed during billing. Please retry."
                )

            cursor.execute("""
                INSERT INTO stock_movements (
                    batch_id,
                    movement_type,
                    quantity,
                    description,
                    movement_date
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                allocation["batch_id"],
                "SALE",
                allocation["quantity"],
                f"Invoice {invoice_number}",
                sale_date
            ))

        # Commit all operations together.
        connection.commit()

        return {
            "success": True,
            "message": "Bill created successfully.",
            "invoice_number": invoice_number,
            "sale_id": sale_id,
            "sale_date": sale_date,
            "subtotal": float(subtotal),
            "discount": float(discount),
            "final_amount": float(final_amount),
            "items": [
                {
                    "medicine_id": a["medicine_id"],
                    "batch_number": a["batch_number"],
                    "quantity": a["quantity"],
                    "unit_price": float(a["unit_price"]),
                    "line_total": float(a["line_total"])
                }
                for a in allocations
            ]
        }

    except HTTPException:
        if connection and connection.is_connected():
            connection.rollback()
        raise

    except Exception as error:
        if connection and connection.is_connected():
            connection.rollback()

        raise HTTPException(
            status_code=500,
            detail=f"Billing failed: {str(error)}"
        )

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# ---------------- VIEW INVOICE ----------------

@app.get("/api/billing/{invoice_number}")
def get_bill(invoice_number: str):

    sales = execute_query("""
        SELECT
            s.id,
            s.invoice_number,
            s.sale_date,
            s.total_amount,
            s.discount,
            s.final_amount,
            c.customer_name,
            c.phone
        FROM sales s
        LEFT JOIN customers c
            ON s.customer_id = c.id
        WHERE s.invoice_number = %s
    """, (invoice_number,))

    if not sales:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found."
        )

    items = execute_query("""
        SELECT
            m.medicine_name,
            m.brand_name,
            b.batch_number,
            si.quantity,
            si.unit_selling_price,
            si.line_total
        FROM sale_items si
        JOIN batches b ON si.batch_id = b.id
        JOIN medicines m ON b.medicine_id = m.id
        WHERE si.sale_id = %s
        ORDER BY si.id
    """, (sales[0]["id"],))

    return {
        "sale": sales[0],
        "items": items
    }
