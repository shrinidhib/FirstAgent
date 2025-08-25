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

class GetRecentPOsInput(BaseModel):
    limit: Union[int, str]  # allow both


# 3. Tool: fetch recent PO data
@tool("get_recent_pos",
      description="Fetches the most recent purchase orders from the ERP system.",
      args_schema=GetRecentPOsInput)
def get_recent_pos(limit: int | str =20):
    """ Fetch recent purchase orders. 
    Input is the number of records to fetch.
    Returns a JSON string of list of dicts of PO data."""

    print("limit: ", limit, type(limit))
    try:
        limit = int(str(limit).strip())
    except Exception:
        limit = 20

    sql = f"""
    SELECT vendor, po_number, po_date, amount
    FROM erp.erp_purchase_orders
    LIMIT {limit} 
    """
    with engine.connect() as conn:
        rows = conn.execute(text(sql)).fetchall()
        records = [
            {
                "vendor": row.vendor,
                "po_number": row.po_number,
                "po_date": str(row.po_date),
                "amount": float(row.amount),
            }
            for row in rows
        ]
    return json.dumps(records) # <-- return JSON string instead of list


class AnomalyInput(BaseModel):
    po_data: Union[str, List[Dict]]
    
@tool("detect_anomalies_fn", args_schema=AnomalyInput)
def detect_anomalies_fn(po_data: Union[str, List[Dict]]) -> str:
    """
    Detect anomalies in purchase orders using the LLM.
    Returns only anomalous POs with their poid and reason.
    Accepts input as list of dicts of PO data, dict wrapper, or string.
    """
    try:

        # Case 1: Already a list
        if isinstance(po_data, list):
            cleaned = po_data

        # Case 2: Dict input
        elif isinstance(po_data, dict):
            if "po_data" in po_data and isinstance(po_data["po_data"], list):
                cleaned = po_data["po_data"]
            else:
                cleaned = [po_data]

        # Case 3: String input
        elif isinstance(po_data, str):
            s = po_data.strip()


            # Remove prefix like `po_data=...`
            if s.startswith("po_data="):
                s = re.sub(r"^po_data\s*=\s*", "", s, flags=re.DOTALL)

            # Fix corrupted floats like 3000.0"
            s = re.sub(r'(\d+\.\d+)"', r"\1", s)

            # Try JSON first
            try:
                parsed = json.loads(s)
            except Exception:
                parsed = ast.literal_eval(s)

            if isinstance(parsed, dict) and "po_data" in parsed:
                cleaned = parsed["po_data"]
            elif isinstance(parsed, dict):
                cleaned = [parsed]
            else:
                cleaned = parsed

        else:
            raise TypeError(f"Unsupported input type: {type(po_data)}")

        # Ensure list of dicts
        if not isinstance(cleaned, list):
            return json.dumps({"error": "Expected a list of purchase orders"}, indent=2)

        po_json = json.dumps(cleaned, indent=2)

        # Prompt for LLM
        prompt = f"""
You are a purchase order data auditor.
Analyze the following purchase orders and detect anomalies in ALL fields.

Purchase Orders:
{po_json}

Today's date is {pd.Timestamp.now().date()}.

Rules:
- Check vendor, po_number, po_date, amount for anomalies.
- Flag duplicates, wrong dates, inconsistent formats, missing values, or suspicious amounts.
- Have low tolerance for format issues in PO number & vendor name.
- When PO number is missing or invalid, use vendor+amount+date for poid.
- Return only anomalous POs and Format strictly in JSON like:
{{
  "anomalies": [
    {{
      "po_number": "PO1234" or "vendor-amount-date" if po_number missing,
      "vendor": "...",
      "po_date": "YYYY-MM-DD",
      "amount": 123.0,
      "reasons": ["detailed reason 1", "reason 2", ...]
    }}
  ]
}}
If none, return: {{"anomalies": []}}
"""
        response = llm.invoke(prompt)

        raw = response.content.strip()

        # Try to extract JSON only
        match = re.search(r'\{[\s\S]*\}', raw)
        if match:
            raw_json = match.group(0)
        else:
            raw_json = '{"anomalies": []}'  # fallback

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
    Example:
    Action: get_recent_pos
    Action Input: {"limit": 20}

Return ONLY valid JSON. 
Do not explain. Do not add extra text. 
Your final answer must be a JSON object.
"""

# 5. Agent
agent = initialize_agent(
    tools=[get_recent_pos, detect_anomalies_fn],
    llm=llm,
    agent=AgentType.ZERO_SHOT_REACT_DESCRIPTION,
    verbose=True,
    agent_kwargs={"system_message": system_prompt},
)

if __name__ == "__main__":
    result = agent.run("""Check 30 recent purchase orders and detect anomalies. 
Return only anomalous POs and Format strictly in JSON like:
{
  "anomalies": [
    {
      "po_number": "PO1234" or "vendor-amount-date" if po_number missing,
      "vendor": "...",
      "po_date": "YYYY-MM-DD",
      "amount": 123.0,
      "reasons": ["detailed reason 1", "reason 2", ...]
    }
  ]
}
If none, return: {"anomalies": []}""")

    # --- Clean LLM output ---
    match = re.search(r'\{[\s\S]*\}', result)
    if match:
        result_json = match.group(0)
    else:
        result_json = '{"anomalies": []}'  # fallback

    result = json.loads(result_json)
    print("Anomalies:", result['anomalies'])
