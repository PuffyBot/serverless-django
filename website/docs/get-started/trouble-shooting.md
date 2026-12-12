# Trouble Shooting

## AWS region

Use the same AWS region for your web app, the dev box launcher and `git-push-s3.py`. The pieces find each other by region: the Dev Box page looks for the `dev-box-launcher` stack in the region your app runs in, and `git-push-s3.py` looks for it in the region you give it. If they differ, you will see messages such as:

- the Dev Box page says there is no `dev-box-launcher` stack in the same region of your AWS account;
- `git-push-s3.py` says the stack `dev-box-launcher` was not found.

Where each one gets its region:

| Piece | Region comes from |
|---|---|
| Web app | `region` in the app's `samconfig.toml` (set by `create-app.py`) |
| Dev box launcher | `region` in `dev-box-launcher/samconfig.toml` |
| `git-push-s3.py` | `--region`, otherwise the `AWS_REGION` environment variable, otherwise `us-west-2` |

`us-west-2` is the default region in the serverless-django templates. If you also make `us-west-2` the default region of your AWS CLI, you can run the commands without a `--region` option:

```bash
aws configure set region us-west-2
```

If you use another region (`us-east-1` or `us-east-2` is also supported), pass `--region us-east-1` to `git-push-s3.py` and to the AWS CLI commands you run, and make sure the launcher is deployed there too.

## Duplicate resource names

When you deploy several web apps, give each one a different app name. Many resource names are made from the app name, and some AWS resources must be unique for the whole account or even globally. Reusing a name makes deployments in different stacks conflict. For example, the DynamoDB table `sam-<app name>-users` is unique within a region, while IAM names such as the app's policy `sam-<app name>-app-policy` are unique across all regions of the account, and S3 bucket names are unique worldwide.

Deleting a stack may also leave some resources behind. Typical leftovers are:

- the dev box git bucket `sam-git-bucket-<account id>-<region>`, which is kept on purpose so your repos are not lost;
- S3 buckets that were not empty (CloudFormation cannot delete a bucket that still has files, so empty it and delete the stack again);
- CloudWatch log groups of the Lambda functions;
- the Elastic IP, security group, IAM role and instance profile of a dev box whose launch failed.

If a deployment fails because a resource already exists or conflicts, find the leftover in the error message, delete it manually (in the AWS console or with the AWS CLI), and try again. Check what is inside before you delete anything. For example, deleting the git bucket removes every repo pushed to it:

```bash
aws s3 ls s3://sam-git-bucket-<account id>-<region> --recursive --summarize
aws s3 rb s3://sam-git-bucket-<account id>-<region> --force
```

## Bedrock AccessDeniedException
When using AI agent for the first time, you may get:
```
Error: Bedrock AccessDeniedException: Your account is currently being verified. Verification normally takes less than 2 hours. Until your account is verified, you may not have access to this operation. If you are still receiving this message after more than 2 hours, please let us know by writing to aws-verification@amazon.com. We appreciate your patience.
```
or
```
Error: Bedrock ResourceNotFoundException: Model use case details have not been submitted for this account. Fill out the Anthropic use case details form before using the model. If you have already filled out the form, try again in 15 minutes.
```

In this case, you can log in your AWS console and go to the Bedrock page; and then find Claude Sonnet 4.6 model and open it where you should be asked to fill in a form; after finish the form, you can go to its playgroud and chat there. If the chat works there, your AI agent should be working in your web app. Please note that:
- after filling in the form, you might need to wait for up to 15 minutes to access the model
- if you cannot find the form in new AWS UI, you can try the old AWS UI.
