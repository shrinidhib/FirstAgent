import clickhouse_connect
from langchain.tools import tool

@tool
def get_all_po_data() -> list:
    """
    Fetch all purchase orders from ClickHouse ERP system.
    """
    client = clickhouse_connect.get_client(
        host="localhost",
        port=8123,
        username="default",
        password="mysecretpassword"
    )
    
    query = """
    SELECT po_number, po_date, vendor, amount
    FROM erp.erp_purchase_orders
    ORDER BY po_date ASC
    """
    
    result = client.query(query)
    return [dict(zip(result.column_names, row)) for row in result.result_rows]
