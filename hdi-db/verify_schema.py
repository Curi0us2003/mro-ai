"""One-off check: connect with the app's runtime HDI credentials (loaded
from default-env.json, never printed) and confirm the deployed tables and
the MANUAL_CHUNKS.EMBEDDING vector width."""
import json
from pathlib import Path

from hdbcli import dbapi

creds = json.loads(Path(__file__).with_name("default-env.json").read_text())[
    "VCAP_SERVICES"
]["hana"][0]["credentials"]

conn = dbapi.connect(
    address=creds["host"],
    port=int(creds["port"]),
    user=creds["user"],
    password=creds["password"],
    encrypt=True,
    sslValidateCertificate=False,
    currentSchema=creds["schema"],
)
cur = conn.cursor()
cur.execute(
    "SELECT TABLE_NAME FROM TABLES WHERE SCHEMA_NAME = CURRENT_SCHEMA ORDER BY TABLE_NAME"
)
print("Tables in container schema:")
for (name,) in cur.fetchall():
    print(" -", name)

cur.execute(
    "SELECT LENGTH FROM TABLE_COLUMNS WHERE SCHEMA_NAME = CURRENT_SCHEMA "
    "AND TABLE_NAME='MANUAL_CHUNKS' AND COLUMN_NAME='EMBEDDING'"
)
row = cur.fetchone()
print("MANUAL_CHUNKS.EMBEDDING width:", row[0] if row else "(not found)")

conn.close()
print("CONNECTION OK")
