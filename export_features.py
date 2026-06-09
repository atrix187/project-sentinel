import sqlite3
import csv
import json
import os
from pathlib import Path

DB_PATH = Path("data/sentinel.db")
OUT_PATH = Path("data/feature_export.csv")

def export_features():
    if not DB_PATH.exists():
        print("Database not found.")
        return
        
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT features FROM feature_snapshots ORDER BY timestamp ASC")
        rows = cursor.fetchall()
        
        if not rows:
            print("No features to export.")
            return
            
        parsed = [json.loads(row[0]) for row in rows]
        headers = list(parsed[0].keys())
        
        with open(OUT_PATH, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(parsed)
            
        print(f"Exported {len(parsed)} feature snapshots to {OUT_PATH}")
    finally:
        conn.close()

if __name__ == "__main__":
    export_features()
