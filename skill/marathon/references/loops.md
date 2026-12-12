# Loops and drivers

Rules for any loop, driver or retry script the lead starts and waits on.

- A loop or driver the lead waits on fails loud: it exits (its exit wakes the lead) after about 3 failed passes in a row or about 55 minutes with work open and no new output, and it reads child-process output as UTF-8 with errors replaced (Windows Python defaults to GBK). Give `wait` a `--max` (55 min default, inside the 1-hour prompt cache) whenever nothing else would wake the lead. Reason: a retry loop that only logged its crash hid a 10-hour stall (2026-12-06).
- A loop or driver runs as one copy only: it takes a lock when it starts (`mkdir` a lock folder holding its PID; exit if the lock exists and that PID is alive, take it over if not; remove it on exit) and is stopped through that PID (`kill <pid>` in the same Git Bash, or `taskkill //PID <pid> //T //F`), then confirmed gone before a new one starts. `pkill -f` does not work in Git Bash on Windows, and a STOP file deleted before a sleeping loop wakes stops nothing. Reason: two copies of one driver queued 19 films twice; most queues and local jobs do not refuse the same content twice.
