# API Invoker

The API invoker is a page for calling your app's APIs by hand. It is mainly for developers to try out and debug APIs. Unlike a general tool such as Postman, it adds your login token to the request headers for you, so there is nothing to copy, paste or set up: sign in, open the page, and send a request.

Open it as an admin from the tools icon in the header, then **Call APIs**. The page is at `/admin/call-apis`.

## Call an API

1. Choose the **method**: `GET`, `POST`, `PUT`, `PATCH` or `DELETE`.
2. Pick one of the built-in admin APIs from the **path prefix** list, then add whatever else the path needs in the text box next to it, such as an item id. The address in front of them is your app's API server, shown on the page. When you run the app locally, it is your local backend.
3. For every method except `GET`, write the **payload** as JSON.
4. Click **Submit**. The response is shown below as formatted JSON, and an error is shown in a red box.

The page sends the request with your token in the `Authorization` header, the same way the rest of your web app does. The request goes out from your browser, so it behaves like a request from the app itself.

### Examples

List the tables the admin page knows about:

| Method | Path prefix | Path | Payload |
|---|---|---|---|
| `GET` | `/api/admin/get-tables` | | |

Find a user by email using the `emailGSI` index:

| Method | Path prefix | Path | Payload |
|---|---|---|---|
| `POST` | `/api/admin/user/query-items` | | `{"indexName": "emailGSI", "indexValue": "admin@example.com"}` |

Read one item, then change a field of it:

| Method | Path prefix | Path | Payload |
|---|---|---|---|
| `GET` | `/api/admin/user/get-item/` | the item id | |
| `POST` | `/api/admin/user/update-item/` | the item id | `{"isAdmin": true}` |

The prefix lists contain the built-in admin APIs (listed in [Admin page](admin-page.md)) for each table, and the Bedrock call used by the admin AI agent. Because they come from the app's tables, a new model added to `AdminModels` shows up in them automatically.

## Advanced mode

Tick **Advanced** to take full control of the request:

- type the **host** yourself (for example `https://your-app.cloudfront.net`) and the whole path, which lets you call any endpoint, including your own, and even another host;
- edit the **headers**, which are a JSON object. They start as `{"Authorization": "<your token>"}`. Click **Reset headers** to go back to that.

In the basic mode the prefix list for `POST` has only the built-in admin APIs, so use Advanced mode for your own `POST` endpoints, for example `https://your-app.cloudfront.net/Prod/api/user/verify-token`.

!!! warning
    Your token is in the headers. In Advanced mode, only send it to hosts that you own. Anyone who gets your token can act as you until it expires.

## Tips

- Only admins can open the page, and the built-in admin APIs also check that you are an admin. A `403` response such as `Not admin!` or `Invalid token!` means the check failed (a token expires after 24 hours of not being used, so sign in again).
- An error in your own controller comes back as `{"err": "..."}` with the status code you gave it. See [Router and Controller](router-controller.md).
- Run the app locally ([Local Run](../get-started/local-run.md)) and the page calls your local backend, so you can debug a controller with `print` statements and see the output in the terminal where `sam local start-api` runs.
