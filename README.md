# Sentinel

A lightweight, local User and Entity Behavior Analytics (UEBA) agent for Windows 11. 
Sentinel learns what normal behavior looks like and flags anomalies. This is Phase 1 (Data Collection).

## Setup

1. Requires Python 3.11.
2. Install dependencies: `pip install -r requirements.txt`
3. Configuration can be found in `sentinel.toml`.
4. Run the agent: `python agent/main.py`

**Important Note for Windows:**
The Windows Event Log collector requires `pywin32` and must be run by a user with event log read permissions (or as an Administrator) to capture all relevant security events.
