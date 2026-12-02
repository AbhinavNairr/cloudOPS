# Demo (about 5 minutes)

Start the stack. Open one private window per account.

## Success

1. As `riley`, request `team-bundle` named `demo-team`. Status: `pending_approval`; no buttons.
2. As `avery`, open the request and **Approve**. The page refreshes until `completed` (~85 s).
3. Show resources and history. Verify: `docker compose exec localstack awslocal s3 ls`

## Failure and recovery

1. Let a different LocalStack account take the bucket name:

   ```sh
   docker compose exec -e AWS_ACCESS_KEY_ID=111111111111 -e AWS_SECRET_ACCESS_KEY=test \
     localstack awslocal s3 mb s3://opskit-demo-fail
   ```

2. As `riley`, request `dev-workspace` named `demo-fail`. It ends `failed` with
   `BucketAlreadyExists` (~60 s).
3. Remove the conflict (same command with `s3 rb` in place of `s3 mb`).
4. As `alex`, press **Retry provisioning**. It ends `completed`; history shows both attempts.
