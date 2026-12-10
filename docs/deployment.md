# AWS Deployment Guide

> [!WARNING]
> Deploying AWS resources incurs usage charges. Do not deploy without explicit approval.

## Prerequisites

1. AWS CLI configured with an IAM user/role having CloudFormation, S3, CloudFront, MediaConvert, Transcribe, SQS, EventBridge, IAM, and Secrets Manager permissions.
2. An RSA-2048 key pair for CloudFront Signed Cookies:
   ```bash
   openssl genrsa -out private_key.pem 2048
   openssl rsa -pubout -in private_key.pem -out public_key.pem
   ```
3. Store `private_key.pem` in AWS Secrets Manager under `aws-video-stream/cloudfront-private-key`.

## Deploy Infrastructure

```bash
aws cloudformation deploy \
  --template-file infrastructure/cloudformation/template.yaml \
  --stack-name aws-video-stream-dev \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    EnvironmentName=dev \
    BucketName=your-unique-aws-video-stream-bucket \
    CloudFrontPublicKeyPem="$(cat public_key.pem)"
```

## Configure Backend for Production AWS Mode

Set in `.env` (or ECS/EC2 environment):
```env
AWS_MOCK_MODE=false
AWS_REGION=us-east-1
S3_BUCKET_NAME=your-unique-aws-video-stream-bucket
MEDIACONVERT_ROLE_ARN=<Output MediaConvertRoleArn>
CLOUDFRONT_DOMAIN=<Output CloudFrontDomain>
CLOUDFRONT_KEY_PAIR_ID=<CloudFront Public Key ID>
SQS_PROCESSING_QUEUE_URL=<Output ProcessingQueueUrl>
DATABASE_URL=mysql+pymysql://user:pass@rds-endpoint:3306/aws_video_stream
```

Run the SQS worker alongside the FastAPI API:
```bash
python -m app.workers.processing_worker
```
