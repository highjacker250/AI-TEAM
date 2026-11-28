#!/usr/bin/env python3
"""Update provider API keys from environment variables"""
import os
import sqlite3
from pathlib import Path

# Load .env file
from dotenv import load_dotenv
load_dotenv()

ROOT = Path(__file__).parent
DB = ROOT / "database.sqlite"

# Get API keys from environment
gemini_key = os.environ.get("GEMINI_API_KEY")
openrouter_key = os.environ.get("OPENROUTER_API_KEY")

print(f"GEMINI_API_KEY from env: {'SET' if gemini_key else 'NOT SET'}")
print(f"OPENROUTER_API_KEY from env: {'SET' if openrouter_key else 'NOT SET'}")

with sqlite3.connect(DB) as conn:
    c = conn.cursor()

    if gemini_key:
        c.execute('UPDATE providers SET api_key=? WHERE id=?', (gemini_key, 'gemini'))
        print("Updated Gemini API key in database")
        c.execute('SELECT api_key FROM providers WHERE id="gemini"')
        row = c.fetchone()
        print(f'New Gemini key: {row[0][:20]}...' if row and len(row[0]) > 20 else row[0])

    if openrouter_key:
        c.execute('UPDATE providers SET api_key=? WHERE id=?', (openrouter_key, 'openrouter'))
        print("Updated OpenRouter API key in database")
        c.execute('SELECT api_key FROM providers WHERE id="openrouter"')
        row = c.fetchone()
        print(f'New OpenRouter key: {row[0][:20]}...' if row and len(row[0]) > 20 else row[0])

    conn.commit()

print("Done")