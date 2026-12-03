import os
import mysql.connector
from datetime import date, timedelta

config = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "medivoice_db")
}

connection = mysql.connector.connect(**config)
cursor = connection.cursor()

try:
    # 1. Add demonstration manufacturers
    manufacturers = [
        "Demo Pharma Labs",
        "Sample Healthcare Ltd",
        "Prototype Medicines Co"
    ]

    manufacturer_ids = {}

    for name in manufacturers:
        cursor.execute(
            "INSERT IGNORE INTO manufacturers (company_name) VALUES (%s)",
            (name,)
        )
        cursor.execute(
            "SELECT id FROM manufacturers WHERE company_name = %s",
            (name,)
        )
        manufacturer_ids[name] = cursor.fetchone()[0]

    # 2. Add demonstration suppliers
    suppliers = ["Demo Supplier One", "Demo Supplier Two"]
    supplier_ids = {}

    for name in suppliers:
        cursor.execute(
            "SELECT id FROM suppliers WHERE supplier_name = %s LIMIT 1",
            (name,)
        )
        result = cursor.fetchone()

        if result:
            supplier_ids[name] = result[0]
        else:
            cursor.execute(
                "INSERT INTO suppliers (supplier_name) VALUES (%s)",
                (name,)
            )
            supplier_ids[name] = cursor.lastrowid

    # 3. Add demonstration medicines
    medicines = [
        ("Paracetamol", "Demo Para 500", "Paracetamol", "500 mg",
         "Tablet", manufacturers[0]),
        ("Cetirizine", "Demo Ceti 10", "Cetirizine", "10 mg",
         "Tablet", manufacturers[1]),
        ("Vitamin C", "Demo C Plus", "Ascorbic Acid", "500 mg",
         "Tablet", manufacturers[2]),
        ("ORS", "Demo ORS", "Oral Rehydration Salts", "Standard",
         "Powder", manufacturers[0]),
        ("Antacid", "Demo Antacid", "Antacid combination", "Standard",
         "Tablet", manufacturers[1])
    ]

    medicine_ids = {}

    for item in medicines:
        name, brand, composition, strength, form, company = item

        cursor.execute("""
            SELECT id FROM medicines
            WHERE medicine_name = %s AND brand_name = %s
            LIMIT 1
        """, (name, brand))

        result = cursor.fetchone()

        if result:
            medicine_ids[brand] = result[0]
        else:
            cursor.execute("""
                INSERT INTO medicines
                (medicine_name, brand_name, composition,
                 strength, dosage_form, manufacturer_id)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                name, brand, composition, strength, form,
                manufacturer_ids[company]
            ))
            medicine_ids[brand] = cursor.lastrowid

    # 4. Add demonstration purchase
    invoice = "DEMO-PURCHASE-001"

    cursor.execute(
        "SELECT id FROM purchases WHERE invoice_number = %s",
        (invoice,)
    )
    result = cursor.fetchone()

    if result:
        purchase_id = result[0]
    else:
        cursor.execute("""
            INSERT INTO purchases
            (supplier_id, invoice_number, purchase_date, total_amount)
            VALUES (%s, %s, %s, %s)
        """, (
            supplier_ids[suppliers[0]],
            invoice,
            date.today(),
            2500.00
        ))
        purchase_id = cursor.lastrowid

    # 5. Add batch-wise demonstration inventory
    batches = [
        ("Demo Para 500", "DEMO-P001", 100, 8.00, 10.00, 45),
        ("Demo Ceti 10", "DEMO-C001", 60, 12.00, 15.00, 90),
        ("Demo C Plus", "DEMO-V001", 80, 20.00, 25.00, 120),
        ("Demo ORS", "DEMO-O001", 50, 8.00, 12.00, 150),
        ("Demo Antacid", "DEMO-A001", 5, 15.00, 20.00, 20)
    ]

    for brand, batch_no, quantity, purchase_price, mrp, days in batches:
        medicine_id = medicine_ids[brand]

        cursor.execute(
            "SELECT id FROM batches WHERE batch_number = %s",
            (batch_no,)
        )

        if cursor.fetchone():
            continue

        expiry = date.today() + timedelta(days=days)

        cursor.execute("""
            INSERT INTO batches (
                medicine_id, purchase_id, supplier_id,
                batch_number, quantity_received,
                quantity_remaining, purchase_price, mrp,
                manufacture_date, expiry_date
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            medicine_id,
            purchase_id,
            supplier_ids[suppliers[0]],
            batch_no,
            quantity,
            quantity,
            purchase_price,
            mrp,
            date.today() - timedelta(days=90),
            expiry
        ))

        batch_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO stock_movements (
                batch_id, movement_type, quantity,
                description, movement_date
            )
            VALUES (%s, %s, %s, %s, NOW())
        """, (
            batch_id,
            "PURCHASE",
            quantity,
            "Initial demonstration stock"
        ))

    connection.commit()

    print("Demo data inserted successfully!")
    print("5 demonstration medicines checked.")
    print("5 demonstration batches checked.")
    print("Manufacturers and suppliers checked.")

except Exception:
    connection.rollback()
    raise

finally:
    cursor.close()
    connection.close()
