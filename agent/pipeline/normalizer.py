def normalize_event(raw_event, collector_name):
    """
    Takes a raw event dictionary and standardizes it for the pipeline.
    
    Expected raw_event structure (minimum):
    {
        "timestamp": int,
        "event_type": str,
        "is_flagged": bool,
        ... (collector specific data) ...
    }
    """
    
    # Extract known keys, put the rest in 'data'
    timestamp = raw_event.get("timestamp", 0)
    event_type = raw_event.get("event_type", "unknown")
    is_flagged = int(raw_event.get("is_flagged", 0))
    
    # Determine severity based on flag
    severity = "high" if is_flagged else "info"

    normalized = {
        "timestamp": timestamp,
        "collector": collector_name,
        "event_type": event_type,
        "severity": severity,
        "data": raw_event,
        "is_flagged": is_flagged
    }
    
    return normalized
