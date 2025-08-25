from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain.tools import tool
from langchain.agents import initialize_agent, AgentType
from sqlalchemy import create_engine, text
from langchain_community.utilities import SQLDatabase
from langchain.agents.agent_toolkits import SQLDatabaseToolkit
from langchain_core.tools import StructuredTool
from typing import List, Dict, Union
from pydantic import BaseModel, Field
import json
import ast
import pandas as pd
import re
from langchain.globals import set_llm_cache
from langchain.cache import InMemoryCache


set_llm_cache(InMemoryCache())
# 1. Model
llm = ChatOpenAI(
    base_url="http://localhost:1234/v1",
    model="qwen/qwen3-1.7b",
    api_key="not-needed",
    temperature=0
)

# 2. DB connection
engine = create_engine("clickhouse+http://default:mysecretpassword@localhost:8123/erp")
db = SQLDatabase(engine)
toolkit = SQLDatabaseToolkit(db=db, llm=llm)

class GetRecentInvoicesInput(BaseModel):
    limit: Union[int, str]  # allow both

# --- Tool: fetch recent invoices ---
@tool("get_recent_invoices",
      description="Fetches the most recent invoices from the ERP system.",
      args_schema=GetRecentInvoicesInput)
def get_recent_invoices(limit: int | str = 20):
    """Fetch recent invoices.
    Input is the number of records to fetch.
    Returns a JSON string of list of dicts.
    """
    try:
        limit = int(str(limit).strip())
    except Exception:
        limit = 20

    sql = f"""
    SELECT invoice_id, vendor, po_number, grn_number,
           invoice_date, posting_date, amount, currency,
           tax_amount, cost_center, created_by
    FROM erp.erp_vendor_invoices
    ORDER BY invoice_date DESC
    LIMIT {limit}
    """
    with engine.connect() as conn:
        rows = conn.execute(text(sql)).fetchall()
        records = [
            {
                "invoice_id": row.invoice_id,
                "vendor": row.vendor,
                "po_number": row.po_number,
                "grn_number": row.grn_number,
                "invoice_date": str(row.invoice_date),
                "posting_date": str(row.posting_date),
                "amount": float(row.amount),
                "currency": row.currency,
                "tax_amount": float(row.tax_amount),
                "cost_center": row.cost_center,
                "created_by": row.created_by,
            }
            for row in rows
        ]
    return json.dumps(records)


class InvoiceAnomalyInput(BaseModel):
    invoice_data: Union[str, List[Dict]]

# --- Tool: detect anomalies in invoices ---
@tool("detect_invoice_anomalies", args_schema=InvoiceAnomalyInput)
def detect_invoice_anomalies(invoice_data: Union[str, List[Dict]]) -> str:
    """
    Detect anomalies in invoices using the LLM.
    Returns only anomalous invoices with reasons as JSON array.
    """
    try:
        # Parse input (string, dict, or list)
        if isinstance(invoice_data, list):
            cleaned = invoice_data
        elif isinstance(invoice_data, dict):
            if "invoice_data" in invoice_data and isinstance(invoice_data["invoice_data"], list):
                cleaned = invoice_data["invoice_data"]
            else:
                cleaned = [invoice_data]
        elif isinstance(invoice_data, str):
            s = invoice_data.strip()
            if s.startswith("invoice_data="):
                s = re.sub(r"^invoice_data\s*=\s*", "", s, flags=re.DOTALL)
            try:
                parsed = json.loads(s)
            except Exception:
                parsed = ast.literal_eval(s)
            if isinstance(parsed, dict) and "invoice_data" in parsed:
                cleaned = parsed["invoice_data"]
            elif isinstance(parsed, dict):
                cleaned = [parsed]
            else:
                cleaned = parsed
        else:
            raise TypeError(f"Unsupported input type: {type(invoice_data)}")

        if not isinstance(cleaned, list):
            return json.dumps({"error": "Expected a list of invoices"}, indent=2)

        inv_json = json.dumps(cleaned, indent=2)

        # Prompt for anomaly detection
        prompt = f"""
You are an invoice data auditor.
Analyze the following invoices and detect anomalies in ALL fields.

Invoices:
{inv_json}

Today's date is {pd.Timestamp.now().date()}.

Rules:
- Check vendor, po_number, grn_number, invoice_id, invoice_date, posting_date, amount, currency, tax_amount, cost_center, created_by for anomalies.
- Flag duplicates, wrong/missing IDs, future or inconsistent dates, wrong tax_amount, mismatched currency, suspicious amounts, missing/invalid cost_center, etc.
- Return only anomalous invoices. Do not return clean/valid ones.
- Format strictly in JSON like:
{{
  {
  "anomalies": [
    {
      "invoice_id": "INV123",
      "reasons": ["detailed reason 1", "reason 2", ...]
    }
  ]
}
}}
If none, return: {{"anomalies": []}}
"""
        response = llm.invoke(prompt)
        raw = response.content.strip()

        match = re.search(r'\{[\s\S]*\}', raw)
        raw_json = match.group(0) if match else '{"anomalies": []}'

        try:
            return json.dumps(json.loads(raw_json), indent=2)
        except Exception:
            return json.dumps({"error": "Failed to parse LLM output", "raw": raw}, indent=2)

    except Exception as e:
        return json.dumps({"error": str(e)}, indent=2)

system_prompt = """
You are an agent that uses tools.

Always answer in the exact format below:

Thought: [your reasoning here]
Action: [tool name from the tool list]
Action Input: [valid JSON input only]

Return ONLY valid JSON. 
Do not explain. Do not add extra text. 
Your final answer must be a JSON object.
"""

# Agent
agent = initialize_agent(
    tools=[get_recent_invoices, detect_invoice_anomalies],
    llm=llm,
    agent=AgentType.ZERO_SHOT_REACT_DESCRIPTION,  
    verbose=True
)



if __name__ == "__main__":
    result = agent.run("""Check 20 recent invoices and detect anomalies.
Return the final result strictly as valid JSON.
Format strictly in JSON like:
{
  {
  "anomalies": [
    {
      "invoice_id": "INV123",
      "reasons": ["detailed reason 1", "reason 2", ...]
    }
  ]
}
}
If none, return: {"anomalies": []}""")

    match = re.search(r'\{[\s\S]*\}', result)
    result_json = match.group(0) if match else '{"anomalies": []}'
    result = json.loads(result_json)
    print("Anomalies:", result['anomalies'])