# Cloud Dev Box

You can launch a EC2 and use built-in AI agent to develop your web app right in your web app.

## Dev box launcher

A dev box is created by a separate CloudFormation stack, `dev-box-launcher`, which must be deployed once in each region where you use dev boxes (`us-west-2` or `us-east-1` or `us-east-2`). If it isn't deployed in your app's region yet (the Dev Box page tells you when it is missing), deploy it:

```bash
cd serverless-django/dev-box-launcher
# open samconfig.toml and make sure `region` is your app's region
sam build && sam deploy
```

The stack also creates the S3 bucket that holds your code for the dev box. It lets dev boxes deploy stacks named `sam-...`, which matches the apps made by `create-app.py`.

## Push repo to S3

The dev box gets your code from an S3 git remote, so push your app there first. In your app's folder:

```bash
cd ../sam-myapp
pip install git-remote-s3      # once
./git-push-s3.py --region us-west-2
```

Use the same region as your app and the `dev-box-launcher` stack. The script finds the launcher's git bucket, adds an `s3` remote for your repo and pushes your branch to it. If the app folder isn't a git repository yet, it creates one (branch `main`, with a first commit of the files that aren't git-ignored) after asking you to confirm; add `--yes` to skip the question. Add `--profile my-profile` if you use a named AWS profile.

Until this push is done, the Dev Box page shows that your repo has not been pushed to the S3 remote. Push again after later changes if you want the next dev box to start from them.

## Launch dev box

Open your app's live URL, log in as an admin, open the Admin menu, go to the **Dev Box** page and click **Launch dev box**. Confirm the question. This starts a small EC2 instance in your AWS account, which keeps costing money until you terminate it.

It may take a couple of minutes to have the dev box ready. The page shows the status as it goes, and when it is **Ready** it shows the dev box URL.

## Develop with AI agent

Go to the dev box URL and log in with your admin account. It is your web app running on the dev box. Click the tools icon in the header and choose **AI Coding** to open the AI coding side bar, then chat with the AI to develop your web app: it can read and change the frontend and backend code and restart the dev servers on the box. See [Dev box AI agent](../guides/dev-box-ai-agent.md) for what it can do.

Changes the agent makes stay on the dev box until you commit them. When there are uncommitted changes, a warning appears under the chat; hover it to see the changed files and click **Commit & Deploy**. That commits and pushes the changes to the S3 remote, then deploys the backend (`sam build && sam deploy`) and the frontend (`./deploy-frontend.sh`) if they changed. This updates your live app.

## Terminate dev box

When you're done, open your app's live URL, go to the **Dev Box** page and click **Terminate dev box**. Confirm the question. The EC2 instance and the resources made for it are removed, and you can launch a new one any time.

!!! warning
    Uncommitted changes on the dev box are gone when you terminate it. Use **Commit & Deploy** first if you want to keep them.
