

\# Cache Failure Scenario



\## Fault

Redis becomes unavailable for 30 seconds due to a simulated crash.



\## Target

Redis cache service.



\## Expected Effect

The API falls back to PostgreSQL when Redis is unavailable. This can increase database load and cause slower responses. Multiple requests fetching the same missing data can also create a cache stampede.



\## Lesson

Applications should handle cache failures gracefully. Redis fail-open behaviour allows requests to continue when the cache is unavailable, while stampede protection prevents many requests from repeatedly fetching the same data.



