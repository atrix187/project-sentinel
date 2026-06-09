# Feature Vector Schema for ML Layer

The `feature_snapshots` table contains a JSON blob per row. Each snapshot represents the state of the system over the trailing 60 seconds.

## Fields

| Feature | Type | Description |
|---|---|---|
| `timestamp` | int | Unix epoch |
| `hour_of_day` | int | 0-23, useful for time-based behavioral clustering |
| `day_of_week` | int | 0-6 (Mon-Sun), to distinguish weekday vs weekend behavior |
| `process_count` | int | Total number of running processes seen in window |
| `new_process_count` | int | Number of processes seen for the *first time ever* |
| `unique_processes` | int | Distinct process names seen |
| `file_write_rate` | float | File modify events per minute |
| `file_delete_rate` | float | File delete events per minute |
| `file_create_rate` | float | File create events per minute |
| `unique_remote_ips` | int | Number of distinct external IPs connected to |
| `new_ip_count` | int | Number of IPs connected to for the *first time ever* |
| `outbound_connection_count`| int | Total active ESTABLISHED outbound connections |
| `failed_logon_count` | int | Windows Event 4625 count |
| `new_service_count` | int | Windows Event 7045 count |
| `avg_wpm` | float | Words per minute typing speed |
| `mouse_event_rate` | float | Mouse movements/clicks per minute |
| `is_idle` | int | 1 if user was idle for the entire 60s window, 0 otherwise |
