import clickhouse_connect
from datetime import date, timedelta
import random

client = clickhouse_connect.get_client(
    host="localhost",
    port=8123,
    username="default",
    password="mysecretpassword"
)

# Drop + recreate
client.command("DROP TABLE IF EXISTS erp.erp_vendor_invoices")
client.command("CREATE DATABASE IF NOT EXISTS erp")

client.command("""
    CREATE TABLE erp.erp_vendor_invoices (
        invoice_id String,
        vendor String,
        po_number String,
        grn_number String,
        invoice_date Date,
        posting_date Date,
        amount Float32,
        currency String,
        tax_amount Float32,
        cost_center String,
        created_by String
    ) ENGINE = MergeTree()
    ORDER BY (vendor, invoice_date, invoice_id)
""")

vendors = ["VendorA", "VendorB", "VendorC", "VendorD", "VendorE"]
cost_centers = ["CC100", "CC200", "CC300"]
users = ["sapuser1", "sapuser2", "sapuser3"]

data = []
start = date(2025, 1, 1)

for i in range(200):
    invoice_id = f"INV{5000+i}"
    vendor = random.choice(vendors)
    po_number = f"PO{1000+random.randint(0, 50)}"
    grn_number = f"GRN{2000+random.randint(0, 50)}"
    invoice_date = start + timedelta(days=random.randint(0, 60))
    posting_date = invoice_date + timedelta(days=random.randint(0, 3))
    amount = random.choice([1000, 1500, 2000, 2500, 3000])
    currency = random.choice(["INR", "USD", "EUR"])
    tax_amount = round(amount * 0.18, 2)  # 18% GST approx
    cost_center = random.choice(cost_centers)
    created_by = random.choice(users)

    # Inject anomalies every 5th record
    if i % 5 == 0:
        anomaly_type = random.choice([
            "duplicate", "missing_po", "invalid_vendor", "negative_amount",
            "zero_amount", "long_vendor", "future_date", "tax_mismatch"
        ])

        if anomaly_type == "duplicate":
            # Force duplicate invoice ID (bad data)
            invoice_id = f"INV_DUP{i//5}"

        elif anomaly_type == "missing_po":
            po_number = ""

        elif anomaly_type == "invalid_vendor":
            vendor = "InvalidVendorName"

        elif anomaly_type == "negative_amount":
            amount = -1 * random.randint(1, 5000)

        elif anomaly_type == "zero_amount":
            amount = 0

        elif anomaly_type == "long_vendor":
            vendor = "VeryVeryVeryLongVendorNameExceedingLimits"

        elif anomaly_type == "future_date":
            invoice_date = date(2050, 1, 1)
            posting_date = invoice_date

        elif anomaly_type == "tax_mismatch":
            tax_amount = round(amount * 0.5, 2)  # unrealistic tax

    data.append((
        invoice_id, vendor, po_number, grn_number,
        invoice_date, posting_date, float(amount),
        currency, float(tax_amount), cost_center, created_by
    ))

client.insert(
    "erp.erp_vendor_invoices",
    data,
    column_names=[
        "invoice_id", "vendor", "po_number", "grn_number",
        "invoice_date", "posting_date", "amount", "currency",
        "tax_amount", "cost_center", "created_by"
    ]
)

print("Inserted 200 rows into erp.erp_vendor_invoices with anomalies.")
