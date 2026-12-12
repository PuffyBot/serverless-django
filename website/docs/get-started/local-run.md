# Local Run

Launch the full stack web app locally for development

You need the [prerequisites](install.md) and an app created and deployed as in the [Quickstart](quickstart.md). Running the backend locally also needs Docker running on your machine, and the frontend needs Node.js with npm.

## Run backend

In your app's root folder (for example `sam-myapp`), build and start the API locally:

```bash
sam build && sam local start-api
```

The API is served at `http://127.0.0.1:3000`. Leave this terminal open; press `Ctrl+C` to stop it.

## Run frontend

In a second terminal, go into the `frontend` folder and start the development server:

```bash
cd frontend
npm install      # the first time only
npm run dev
```

Open the address it prints (usually `http://localhost:5173`) in your browser. The local frontend talks to the local backend on port 3000.

!!! warning
    The local app connects to the same cloud DynamoDB table that the live app uses. That is why your login works locally and you see the same data. It also means that changes you make to data in the local app change the live app's data too.

## Make changes

- **Frontend changes** are hot-loaded: save a file and the browser updates right away.
- **Backend changes** need a restart. Stop the backend with `Ctrl+C` and run `sam build && sam local start-api` again.
- **Changes to `template.yaml`** (tables, permissions and other cloud resources) live in AWS, so run `sam deploy` for them to take effect, even when you run locally.

## Deploy changes to be live

When your changes work locally, publish them:

- **Backend:** `sam build && sam deploy`
- **Frontend:** `./deploy-frontend.sh`

Run each from your app's root folder. A change that touches both needs both commands.
