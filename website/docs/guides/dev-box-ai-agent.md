# Dev Box AI Agent

The dev box AI agent is a coding assistant that runs inside your [dev box](../get-started/dev-box.md) and develops directly on your code base. Its chat is a side bar right on your web app, so you are coding your web app on your web app: ask for a change, and watch it appear in the same page.

You use it from the dev box's URL, not from your live app. Open the tools icon in the header and choose **AI Coding** to show or hide the side bar. Drag its right edge to make it wider or narrower.

## What you can do

Describe what you want in plain language, for example:

- "Add a `notes` table with a title and a body, and an admin page to list it."
- "The login form should show an error when the password is wrong."
- "Why does `/api/admin/get-tables` return a 500? Look at the backend logs."

The agent reads your code, makes the changes, and checks the result. Each step it takes is shown as a small badge above its reply (for example the files it read and the commands it ran).

- **Frontend changes show up right away.** The dev box runs the Vue development server, which hot-loads every saved file into the page you're looking at.
- **Backend changes** need the backend to restart. The agent does it for you (`sam build` and `sam local start-api`) and reads the logs to see whether it came back up.

The conversation is saved on the dev box for your account. If you reload the page or close the tab, the last 10 messages come back and the agent still remembers the recent conversation. A request that is already running keeps going without you.

## How it works

```text
 Browser: your web app on the dev box, with the side bar
   │  wss://<dev box>/ws   (you must be an admin)
   ▼
 coding agent server on the dev box ── Claude Sonnet 4.6 on Amazon Bedrock
   │
   ├─ read / write / search code in your project
   ├─ run commands
   └─ restart the frontend and backend dev servers
```

1. When the side bar opens, it connects to a small server on the dev box and sends your login token. The server asks your live app's API to confirm that the token belongs to an admin, and refuses everyone else.
2. Your message goes to Claude Sonnet 4.6 on Amazon Bedrock, together with a list of tools.
3. Claude asks for tools: read a file, search the code, edit a file, run a command, restart a dev server, read a dev server's log. The server runs them on the dev box and returns the results. This repeats, up to 25 steps per request, until Claude gives its answer.

The tools can only touch your project folder. Secrets and generated folders (`.git`, `.env` files, `node_modules`, `venv`, `.aws-sam`, and the agent's own folder) are off limits, and a command can't use a shell, so pipes and `&&` don't work. A command is stopped after 120 seconds.

!!! warning
    The agent changes files and runs commands **automatically**, with no approval step, and the dev box has permissions to your AWS account (it can deploy your app and use your data). Use the dev box for development only, read what the agent did, and don't paste secrets into the chat.

## Commit and deploy

The agent's changes live only on the dev box. When there are uncommitted changes, a warning button appears under the chat. Hover it to see the changed files, and click **Commit & Deploy**. After you confirm, it:

1. commits the changes (Claude writes the commit message) and pushes them to the S3 git remote;
2. runs `sam build && sam deploy`, if the backend changed;
3. runs `./deploy-frontend.sh`, if the frontend changed.

It then shows the result in the chat, with your app's URL. This updates your **live** app, so look at the list of changed files first. If a step fails, the remaining steps are skipped and you see the end of the failing command's output.

Terminating the dev box throws away anything you haven't committed, so use **Commit & Deploy** first. See [Cloud Dev Box](../get-started/dev-box.md).

## Limits

- One request runs at a time. A request stops after 25 steps, and a long tool result is cut off after 20,000 characters.
- The agent remembers the last 20 requests of the conversation, and the page shows the last 10 messages after a reload.
- You pay for the Bedrock usage on your AWS bill, and for the EC2 instance for as long as the dev box runs.
- To use a different Bedrock model, set `CODING_AGENT_MODEL_ID` for the dev box. The model must be available to your AWS account in the app's region.
