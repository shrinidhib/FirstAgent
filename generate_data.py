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
client.command("DROP TABLE IF EXISTS erp.erp_purchase_orders")
client.command("CREATE DATABASE IF NOT EXISTS erp")

client.command("""
    CREATE TABLE erp.erp_purchase_orders (
        po_number String,
        po_date Date,
        vendor String,
        amount Float32
    ) ENGINE = MergeTree()
    ORDER BY po_date
""")

vendors = ["VendorA", "VendorB", "VendorC", "VendorD", "VendorE"]

data = []
start = date(2025, 1, 1)

for i in range(200):
    po_number = f"PO{1000+i}"
    po_date = start + timedelta(days=random.randint(0, 60))
    vendor = random.choice(vendors)
    amount = random.choice([1000, 1500, 2000, 2500, 3000])

    if i % 5 == 0:
        anomaly_type = random.choice([
            "po_number", "po_date", "vendor", "amount",
            "negative_amount", "zero_amount", "long_vendor",
            "missing_date"
        ])
        
        if anomaly_type == "po_number":
            po_number = random.choice(["123", "POX", "PO9999999999", ""])  

        elif anomaly_type == "po_date":
            po_date = random.choice([date(1999, 1, 1), date(2050, 1, 1)])  

        elif anomaly_type == "vendor":
            vendor = random.choice(["", "VendorZ", "InvalidVendor", "TestVendor"])  

        elif anomaly_type == "amount":
            amount = random.choice([50, 99999, 50000, 75000])  

        elif anomaly_type == "negative_amount":
            amount = -1 * random.randint(1, 1000)  # negative anomaly

        elif anomaly_type == "zero_amount":
            amount = 0  # zero purchase order amount

        elif anomaly_type == "long_vendor":
            vendor = "VeryVeryVeryLongVendorNameExceedingLimits"

        elif anomaly_type == "missing_date":
            po_date = date(1970, 1, 1)  # ClickHouse fallback for missing

    data.append((po_number, po_date, vendor, float(amount)))

client.insert(
    "erp.erp_purchase_orders",
    data,
    column_names=["po_number", "po_date", "vendor", "amount"]
)

print("Inserted 200 rows with a richer set of anomalies.")
