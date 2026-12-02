# Runbook: failed or stuck provisioning

1. **Inspect the request.** Sign in as `alex`, open the request, read the error and history.
2. **Check worker logs:** `docker compose logs --tail=100 worker`
3. **Check LocalStack:**
   `docker compose ps` and
   `docker compose exec localstack curl -s http://localhost:4566/_localstack/health`
4. **Fix the cause.** For `BucketAlreadyExists`, something outside this request owns the name
   (see the demo). For timeouts, `docker compose restart localstack`.
5. **Retry:** the *Retry provisioning* button (admin), or
   `curl -X POST -u alex:demo-alex http://127.0.0.1:8000/api/requests/ID/retry`.
   A request stuck in `provisioning` (for example, LocalStack restarted and dropped the job)
   can be retried the same way.
6. **Record the result.** The audit history records the retry and outcome automatically.
   Note the cause and fix in your own ticket; the portal has no notes field.
