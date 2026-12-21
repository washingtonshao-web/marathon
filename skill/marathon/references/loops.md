# Loops and drivers

Use a single active job per task. Check the running process and previous result before resubmitting. Hold a lock for the lifetime of the job, record its process ID and release the lock on exit. Verify that the original process has ended before retiring a stale lock.

Bound retries and report stalled work. Useful defaults are three consecutive failures or 55 minutes without progress, adjusted for the job. Capture the last successful step and the error. Use the host's supported waiting mechanism and check status after a timeout.

On cancellation, request a graceful stop, collect completed results and confirm that child processes have also ended. Do not terminate unrelated tasks.
