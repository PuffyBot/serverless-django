# Install

## Prerequisites

### 1. An AWS account

You need an AWS account, or credentials for an existing account with administrator-level access (for example an admin role). Deploying creates IAM roles, Lambda functions, API Gateway, DynamoDB tables, S3 buckets and CloudFront distributions, so the credentials must be allowed to create all of those.

### 2. AWS CLI

Install the AWS CLI by following the
[AWS CLI installation guide](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html),
then log in with your AWS credentials:

```bash
aws configure          # access key ID, secret access key, default region and output format
```

If your organization uses IAM Identity Center (SSO), use `aws configure sso` instead.

Check that it works and that you are in the account you expect:

```bash
aws --version
aws sts get-caller-identity
```

### 3. SAM CLI

Install the AWS SAM CLI by following the
[SAM CLI installation guide](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html),
then check it:

```bash
sam --version
```

## Install

For now, installing means cloning the repository:

```bash
git clone https://github.com/jianghengle/serverless-django.git
cd serverless-django
```

That's all. Next, follow the [Quickstart](quickstart.md) to deploy your first app.
