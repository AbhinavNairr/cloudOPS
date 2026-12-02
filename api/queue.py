import os

import boto3

QUEUE = "opskit-jobs"


def client():
    return boto3.client(
        "sqs",
        endpoint_url=os.environ["AWS_ENDPOINT_URL"],
        region_name="us-east-1",
        aws_access_key_id="test",  # dummy LocalStack credentials
        aws_secret_access_key="test",
    )


def url(sqs):
    # create_queue is idempotent; this also recreates the queue after a LocalStack restart
    return sqs.create_queue(QueueName=QUEUE, Attributes={"VisibilityTimeout": "300"})["QueueUrl"]


def send(request_id):
    sqs = client()
    sqs.send_message(QueueUrl=url(sqs), MessageBody=str(request_id))
