# Demo (about 5 minutes)

Start the stack. Open one private window per account.

## Success

1. As `riley`, request `team-bundle` named `demo-team`. Status: `pending_approval`; no buttons.
2. As `avery`, open the request and **Approve**. The page refreshes until `completed` (~70 s).
3. Show resources and history. Verify: `docker compose exec floci awslocal s3 ls`

## Failure and recovery

1. Create a conflicting queue by hand, with settings the template does not use:

   ```sh
   docker compose exec floci awslocal sqs create-queue --queue-name opskit-demo-fail \
     --attributes VisibilityTimeout=999
   ```

2. As `riley`, request `dev-workspace` named `demo-fail`. It ends `failed` with
   `QueueAlreadyExists`.
3. Remove the conflict:

   ```sh
   docker compose exec floci awslocal sqs delete-queue \
     --queue-url http://floci:4566/000000000000/opskit-demo-fail
   ```

4. As `alex`, press **Retry provisioning**. It ends `completed`; history shows both attempts.
