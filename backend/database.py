
import os
import mysql.connector
from mysql.connector import Error


DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("DB_PORT", "3306")),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "medivoice_db")
}


def get_connection():
    """Connect to MediVoice AI MySQL database."""
    return mysql.connector.connect(**DB_CONFIG)


def initialize_database():
    """Create all 10 MediVoice AI tables."""

    connection = None
    cursor = None

    try:
        connection = get_connection()
        cursor = connection.cursor()

        tables = [

            # 1. Manufacturers
            """
            CREATE TABLE IF NOT EXISTS manufacturers (
                id INT AUTO_INCREMENT PRIMARY KEY,
                company_name VARCHAR(255) NOT NULL UNIQUE,
                contact VARCHAR(100)
            ) ENGINE=InnoDB
            """,

            # 2. Medicines
            """
            CREATE TABLE IF NOT EXISTS medicines (
                id INT AUTO_INCREMENT PRIMARY KEY,
                medicine_name VARCHAR(255) NOT NULL,
                brand_name VARCHAR(255),
                composition TEXT,
                strength VARCHAR(100),
                dosage_form VARCHAR(100),
                manufacturer_id INT,
                FOREIGN KEY (manufacturer_id)
                    REFERENCES manufacturers(id)
            ) ENGINE=InnoDB
            """,

            # 3. Suppliers
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id INT AUTO_INCREMENT PRIMARY KEY,
                supplier_name VARCHAR(255) NOT NULL,
                contact VARCHAR(100),
                address TEXT
            ) ENGINE=InnoDB
            """,

            # 4. Customers
            """
            CREATE TABLE IF NOT EXISTS customers (
                id INT AUTO_INCREMENT PRIMARY KEY,
                customer_name VARCHAR(255) NOT NULL,
                phone VARCHAR(30),
                customer_type VARCHAR(50) DEFAULT 'regular'
            ) ENGINE=InnoDB
            """,

            # 5. Purchases
            """
            CREATE TABLE IF NOT EXISTS purchases (
                id INT AUTO_INCREMENT PRIMARY KEY,
                supplier_id INT,
                invoice_number VARCHAR(100),
                purchase_date DATE NOT NULL,
                total_amount DECIMAL(12,2) DEFAULT 0,
                FOREIGN KEY (supplier_id)
                    REFERENCES suppliers(id)
            ) ENGINE=InnoDB
            """,

            # 6. Batch-wise inventory
            """
            CREATE TABLE IF NOT EXISTS batches (
                id INT AUTO_INCREMENT PRIMARY KEY,
                medicine_id INT NOT NULL,
                purchase_id INT,
                supplier_id INT,
                batch_number VARCHAR(100) NOT NULL,
                quantity_received INT NOT NULL,
                quantity_remaining INT NOT NULL,
                purchase_price DECIMAL(12,2) NOT NULL,
                mrp DECIMAL(12,2) NOT NULL,
                manufacture_date DATE,
                expiry_date DATE NOT NULL,
                CHECK (quantity_received >= 0),
                CHECK (quantity_remaining >= 0),
                CHECK (purchase_price >= 0),
                CHECK (mrp >= 0),
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(id),
                FOREIGN KEY (purchase_id)
                    REFERENCES purchases(id),
                FOREIGN KEY (supplier_id)
                    REFERENCES suppliers(id),
                INDEX idx_batch_expiry (expiry_date),
                INDEX idx_batch_medicine (medicine_id)
            ) ENGINE=InnoDB
            """,

            # 7. Customer-specific prices
            """
            CREATE TABLE IF NOT EXISTS customer_medicine_prices (
                id INT AUTO_INCREMENT PRIMARY KEY,
                customer_id INT NOT NULL,
                medicine_id INT NOT NULL,
                selling_price DECIMAL(12,2) NOT NULL,
                FOREIGN KEY (customer_id)
                    REFERENCES customers(id),
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(id),
                UNIQUE KEY unique_customer_medicine
                    (customer_id, medicine_id),
                CHECK (selling_price >= 0)
            ) ENGINE=InnoDB
            """,

            # 8. Sales
            """
            CREATE TABLE IF NOT EXISTS sales (
                id INT AUTO_INCREMENT PRIMARY KEY,
                customer_id INT,
                invoice_number VARCHAR(100) UNIQUE,
                sale_date DATETIME NOT NULL,
                total_amount DECIMAL(12,2) DEFAULT 0,
                discount DECIMAL(12,2) DEFAULT 0,
                final_amount DECIMAL(12,2) DEFAULT 0,
                FOREIGN KEY (customer_id)
                    REFERENCES customers(id)
            ) ENGINE=InnoDB
            """,

            # 9. Sale items
            """
            CREATE TABLE IF NOT EXISTS sale_items (
                id INT AUTO_INCREMENT PRIMARY KEY,
                sale_id INT NOT NULL,
                batch_id INT NOT NULL,
                quantity INT NOT NULL,
                unit_selling_price DECIMAL(12,2) NOT NULL,
                line_total DECIMAL(12,2) NOT NULL,
                CHECK (quantity > 0),
                CHECK (unit_selling_price >= 0),
                FOREIGN KEY (sale_id)
                    REFERENCES sales(id),
                FOREIGN KEY (batch_id)
                    REFERENCES batches(id)
            ) ENGINE=InnoDB
            """,

            # 10. Stock movement history
            """
            CREATE TABLE IF NOT EXISTS stock_movements (
                id INT AUTO_INCREMENT PRIMARY KEY,
                batch_id INT NOT NULL,
                movement_type VARCHAR(50) NOT NULL,
                quantity INT NOT NULL,
                description TEXT,
                movement_date DATETIME NOT NULL,
                FOREIGN KEY (batch_id)
                    REFERENCES batches(id)
            ) ENGINE=InnoDB
            """
        ]

        for table_sql in tables:
            cursor.execute(table_sql)

        connection.commit()

        print("MediVoice AI MySQL database initialized!")
        print("All 10 tables created or already exist.")

    except Error as error:
        if connection and connection.is_connected():
            connection.rollback()
        print("Database error:", error)

    finally:
        if connection and connection.is_connected():
            cursor.close()
            connection.close()


if __name__ == "__main__":
    initialize_database()
