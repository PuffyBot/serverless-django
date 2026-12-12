# Quickstart

Get a fullstack web application online in 5 minutes.

Before you start, finish the [install steps](install.md): an AWS account with the AWS CLI logged in, the SAM CLI, and a clone of the `serverless-django` repository.

## Create an app

`create-app.py` makes a new app by copying the `sam-example` folder into the folder next to your clone, and then changing the app name and region in the copy.

```bash
cd serverless-django
./create-app.py myapp --region us-west-2
cd ../sam-myapp
```

- The app is named `sam-<app name>`, so the command above creates `../sam-myapp`.
- The app name uses lowercase letters, digits and single hyphens, and starts with a letter.
- The region is `us-west-2` (the default) or `us-east-1` or `us-east-2`.
- Run `./create-app.py` with no arguments to be asked for the name and region instead.

## Build and deploy

From the new app's folder, deploy the backend (API, database and hosting), then publish the frontend:

```bash
sam build && sam deploy
./deploy-frontend.sh
```

- `sam deploy` shows the changes it is about to make and asks you to confirm. The first deployment creates the whole stack and can take several minutes, mostly for CloudFront.
- `./deploy-frontend.sh` builds the Vue frontend, uploads it to the app's S3 bucket and refreshes the CloudFront cache. It prints the URL of your app when it finishes. Pass an AWS profile name as an argument if you don't use the default one: `./deploy-frontend.sh my-profile`.

Open that URL. Your web app is live online.

!!! note
    `sam build` needs the Python version the app's Lambda runs on (3.14) on your machine, and `deploy-frontend.sh` needs Node.js with npm. If you don't have Python 3.14, run `sam build --use-container` instead (it needs Docker).

## Add the first admin and log in

The app starts with no users. Create the first admin directly in its database with `backend/create_admin.py`:

```bash
cd backend
pip install boto3 bcrypt
python create_admin.py --email admin@example.com --username admin
```

It asks for a password (at least 8 characters) and doesn't keep it in your shell history. If you use a named AWS profile, add `--profile my-profile`. The region defaults to the one you chose in `create-app.py`.

Then open your app's URL and log in with that email and password.

## Explore

Once you are logged in as an admin, the Admin menu gives you the built-in tools:

- **DB admin explorer:** browse, query and edit the items in your DynamoDB tables. See [Admin page](../guides/admin-page.md).
- **APIs invoker:** call your app's API endpoints from the browser, with your login token. See [API invoker](../guides/api-invoker.md).
- **Admin AI agent:** ask questions about your data in plain language, answered by Claude on Amazon Bedrock. See [Admin AI agent](../guides/admin-ai-agent.md).
