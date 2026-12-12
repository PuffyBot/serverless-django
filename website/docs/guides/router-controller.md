# Router and Controller

The backend is one Lambda function with a layered, model-controller design. A request goes down through the layers and the response comes back up:

```text
API Gateway event
      │
      ▼
  router.py  ── finds the controller for the method and path
      │
      ▼
  controllers/  ── checks access (decorators), validates input, runs the logic
      │
      ▼
  models/  ── one class per DynamoDB table: fields, indexes, business rules
      │
      ▼
  services/dynamo_service.py  ── the only code that calls DynamoDB
      │
      ▼
  DynamoDB
```

There is no "view" layer because the backend returns JSON. The Vue frontend is the view.

| Layer | Where | Its job |
|---|---|---|
| Router | `backend/app/router.py`, `my_http.py` | Turn the API Gateway event into a request, match it to a controller, turn the result into a response |
| Controller | `backend/app/controllers/` | One function per endpoint; access control, input checks, calls to models |
| Model | `backend/app/models/` | Describe a table and its rules; read and write items |
| DynamoDB service | `backend/app/services/dynamo_service.py` | Thin wrapper around the DynamoDB API |

## Router

`router.handle` is the Lambda entry point. For each request it:

1. builds a request object (`MyReq`) with the `path`, `method`, `body` (parsed JSON, or the raw text if it isn't valid JSON), `headers`, `queryStringParameters`, and the `token` taken from the `Authorization` header;
2. looks for a route that matches the method and path;
3. calls the controller function and wraps whatever it returns in a JSON response (`MyResp`) with the CORS headers;
4. turns errors into JSON as well: a `MyError('message', 403)` becomes `{"err": "message"}` with status 403, any other exception becomes a 500, and an unknown path is a 404.

Routes are plain tuples of method, path and controller function. A `:name` in the path is a placeholder, and its value is passed to the controller as an argument:

```python
('POST', '/api/user/auth-user', user_controller.auth_user),
('POST', '/api/admin/:model_name/query-items', query_items),
```

The routes for login are listed in `router.py`. Each controller module exports its own list (`AdminRoutes` in `admin_controller.py`) that the router adds with `router.add_handlers(...)`. `OPTIONS` requests (the browser's CORS preflight) get an empty successful response before any route is matched.

## Controllers

A controller is a function that takes the request, plus any path placeholders, and returns data to send back as JSON:

```python
@admin_required
def get_item(req, model_name, id):
    ModelClass = get_model_class(model_name)
    item = ModelClass.get(id)
    if item is None:
        raise MyError('Item not found: ' + model_name + ' ' + id, 404)
    return item.data
```

Controllers read `req.body`, `req.user` and so on, call models for data, and raise `MyError(message, status)` to answer with an error. They never call DynamoDB directly.

### Access control with decorators

Who may call an endpoint is decided in the controller layer, with decorators in `my_http.py` placed above the function:

| Decorator | Who gets through |
|---|---|
| none | Anyone. Used for login (`auth_user`). |
| `@user_required` | A logged-in user: the request's token must belong to a user, and must not have been unused for more than 24 hours. |
| `@admin_required` | A logged-in user whose `isAdmin` is true. |
| `@group_required(['editors'])` | A user who belongs to at least one of the listed groups (the user's `groups` list). |

Failed checks answer 403 (`Cannot find user!`, `Invalid token!`, `Not admin!` or `Your group is not allowed!`). Each successful call also refreshes the token's last-used time, so a token expires only after 24 hours of not being used.

`@group_required` does not log anybody in; it only looks at the user that `@user_required` or `@admin_required` has already found. So put it below one of them:

```python
@user_required
@group_required(['editors', 'reviewers'])
def publish_post(req, post_id):
    ...
```

Used alone it rejects every request, which is the safe way to fail. Because the checks are decorators, you can see an endpoint's access rule right at its definition, and granting a user access is a matter of setting their group or admin flag.

## Models

A model class describes one DynamoDB table. The base class `Model` gives every model the same methods, so a new table needs very little code:

```python
class UserModel(Model):
    TableName = 'sam-myapp-users'
    GSIs = {'emailGSI': 'email', 'tokenGSI': 'token'}      # secondary indexes
    Fields = [
        ('id', 'str'),                                      # the first field is the table key
        ('email', 'email', 'readonly'),
        ('username', 'str', 'required'),
        ('isAdmin', 'bool'),
        ('groups', 'list'),
        ...
    ]
```

- `get(key)`, `get_by_index(index, value)`, `query(...)`, `scan(...)`, `create(data)`, `update(key, updates)` and `delete(key)` come from the base class. Only attributes listed in `Fields` are stored or updated.
- Models hold the rules of their data. `UserModel` hashes passwords with bcrypt, creates and checks tokens, rejects duplicate emails, escapes usernames, and keeps the password hash and token out of the data it returns.
- `Fields` also describes the model to the built-in admin pages, so the DB admin explorer can show and edit it.

## DynamoDB service

`dynamo_service.py` is the only place that talks to DynamoDB. It offers `get_item`, `create_item`, `update_item`, `delete_item`, `query` (on an index), `scan` and `increment_attr`, and it keeps table handles between calls while the Lambda stays warm. Models call these functions instead of using boto3, so a change in how data is stored stays in one place.

## Adding an endpoint

1. Write the controller function and put the decorator that matches who may call it above it.
2. Add its route to the controller module's route list, or add a new list and register it in `router.py` with `router.add_handlers(...)`.
3. If it needs a new table, add the table in `template.yaml`, add a model class in `models/`, and list the model in `AdminModels` in `admin_controller.py` to see it in the DB admin explorer.

Then run `sam build && sam local start-api` to try it locally.
