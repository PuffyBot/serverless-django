# Serverless Architecture

A serverless django app has no servers for you to run. The frontend is a set of static files, the backend is a function that runs only when a request arrives, and the data lives in a managed database. Everything is defined in one file, `template.yaml`, and deployed to your own AWS account as one CloudFormation stack.

## The big picture

```text
                         ┌──────────────────────────────────────────┐
                         │             your AWS account             │
                         │                                          │
 Browser ──── HTTPS ───► │  CloudFront ── /Prod/api/* ─► API Gateway ─► Lambda ─► DynamoDB
                         │      │                                   │
                         │      └─ everything else ─► S3 bucket     │
                         │                           (the built     │
                         │                            Vue frontend) │
                         └──────────────────────────────────────────┘
```

Users only ever talk to one address, the CloudFront URL. Pages and scripts come from S3. Calls to `/Prod/api/...` go to the backend.

## The components

### CloudFront: the front door

[Amazon CloudFront](https://aws.amazon.com/cloudfront/) is a content delivery network. In your app it:

- serves the app over HTTPS from edge locations close to your users (page requests over plain HTTP are redirected to HTTPS, and API requests must use HTTPS);
- sends requests for `/Prod/api/*` to API Gateway, and every other request to the S3 bucket. Because the frontend and the API share one address, the browser makes no cross-origin calls, and the frontend simply calls `/Prod/api/...`;
- runs a small CloudFront Function that rewrites page paths such as `/admin/call-apis` to `/index.html`, so the Vue router can handle them on a page refresh;
- caches the static files (the built scripts and styles are cached for a year, and `index.html` is always revalidated so a new deployment shows up right away). API responses are never cached.

### S3: the frontend files

[Amazon S3](https://aws.amazon.com/s3/) stores the built Vue app: `index.html` and the JavaScript, CSS and images. `./deploy-frontend.sh` builds the frontend, uploads it here and refreshes the CloudFront cache. The bucket is private and encrypted. Only your CloudFront distribution may read from it (through an Origin Access Control), so nobody can bypass CloudFront or list the bucket.

### API Gateway: the API endpoint

[Amazon API Gateway](https://aws.amazon.com/api-gateway/) receives the API calls from CloudFront and hands each one to the Lambda function. SAM creates it for you from the `Events` of the function in `template.yaml`: every `GET`, `POST` and `OPTIONS` request under the `Prod` stage goes to the same function. API Gateway gives a request at most 29 seconds, so API calls should be short.

### Lambda: the backend

[AWS Lambda](https://aws.amazon.com/lambda/) runs your Python code. The whole backend is one function (`MyAppFunction`, Python on arm64):

- AWS starts the function when a request arrives, runs it, and bills you only for the time it runs. With no traffic, nothing runs and nothing is billed. With a lot of traffic, AWS runs many copies in parallel.
- `app/router.py` is the entry point. It reads the request path and method and calls the matching controller function in `app/controllers/`, which uses the models in `app/models/` to read and write data.
- Login works with a token: the browser sends it in the `Authorization` header, and the backend looks the user up by that token in DynamoDB. The `admin_required` decorator rejects requests that are not from an admin.
- The function runs with its own IAM role, which allows it to use only what it needs: its DynamoDB table, Amazon Bedrock for the admin AI agent, and so on.

### DynamoDB: the data store

[Amazon DynamoDB](https://aws.amazon.com/dynamodb/) is a managed NoSQL database. Your app starts with a users table (`sam-<app name>-users`), defined in `template.yaml` with a key (`id`) and two secondary indexes (`emailGSI`, `tokenGSI`) for looking users up by email or token.

- **Nothing to run.** There is no database server to size, patch or restart, and no connection pool. The function calls the DynamoDB API over HTTPS with its IAM permissions.
- **No schema migrations.** Only the key and index attributes are declared. Every other field is just stored with the item, so adding a field is a code change: start writing it. There are no `ALTER TABLE` scripts or migration steps to run on release day.
- **On-demand billing.** You pay per read and write plus storage, and it scales with your traffic by itself.
- **Plan your lookups.** DynamoDB reads items by key or by an index, not with joins or ad-hoc SQL. You decide the access patterns up front and declare the indexes in `template.yaml`. To add a table, add a resource there and a model class in `app/models/`.

## Why serverless

**No servers to maintain.** You never create, patch or monitor a server. AWS runs the operating systems, the database engine and the web servers, patches them and upgrades them. There is no OS upgrade, no database engine upgrade and no "end of life" version to chase, so there is almost no maintenance burden. What remains is your own code and your Python runtime version, which you update when you choose to.

**It scales and costs by use.** A quiet app costs very little. A busy day needs no capacity planning.

**One definition, one command.** Because the whole stack is code in `template.yaml`, `sam deploy` creates or updates all of it, and you can build the same app again in another account or region.

## Your data stays yours

The data lives in a DynamoDB table in your own AWS account, separately from the code that uses it. Even without the web app or the APIs, the data is still available and accessible to its owner: you can browse and query the table in the DynamoDB console, read it with the AWS CLI or SDKs, run PartiQL queries, or export it to S3. Taking the website down, or breaking a backend release, does not make the data unreachable.

!!! note
    The tables belong to the CloudFormation stack, so deleting the stack deletes them. Export or back up anything you want to keep before you delete a stack. You can turn on DynamoDB point-in-time recovery for continuous backups.
