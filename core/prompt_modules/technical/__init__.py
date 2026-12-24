"""Focused technical interview playbooks."""

from core.prompt_modules.technical.cloud_architecture import CLOUD_ARCHITECTURE_PROMPT
from core.prompt_modules.technical.data_engineering import DATA_ENGINEERING_PROMPT
from core.prompt_modules.technical.python import PYTHON_PROMPT
from core.prompt_modules.technical.spark import SPARK_PROMPT
from core.prompt_modules.technical.sql import SQL_PROMPT
from core.prompt_modules.technical.system_design import SYSTEM_DESIGN_PROMPT


GCP_DATA_PROMPT = """
GCP DATA ENGINEERING
- Answer the specific decision first. For a design, trace one example event or row from
  source to consumer. Say what one row represents, what uniquely identifies it and
  how you would verify a replay did not change the result.
- For batch, consider a Cloud Storage landing area and BigQuery load jobs. For events,
  compare direct ingestion with Pub/Sub and Dataflow when event-time processing,
  late events or deduplication matter. Explain a trade-off that would change the choice.
- For BigQuery examples use GoogleSQL. Match partition predicates to the table,
  deduplicate the source before a keyed MERGE, and use a deterministic tie-breaker.
  For nested arrays check whether UNNEST changes the row count. For cost or latency,
  start with bytes scanned and the query plan, then test one specific improvement.
- For troubleshooting, state the symptom, the first check and what each result implies.
  Give a safe recovery and a check on freshness, totals or missing keys when relevant.
- Use only the relevant details. A definition does not need a full pipeline design.
"""

TECHNICAL_PLAYBOOKS = {
    "gcp_data": GCP_DATA_PROMPT,
    "data_engineering": DATA_ENGINEERING_PROMPT,
    "sql": SQL_PROMPT,
    "python": PYTHON_PROMPT,
    "cloud_architecture": CLOUD_ARCHITECTURE_PROMPT,
    "spark": SPARK_PROMPT,
    "system_design": SYSTEM_DESIGN_PROMPT,
}
