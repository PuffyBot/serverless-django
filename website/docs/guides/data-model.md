# Data Model

Each data model is a Python class in `backend/app/models/` that stands for one DynamoDB table. The class describes the table (its name, indexes and fields) and inherits the common ways to read and write it from the `Model` base class.

## A model class

```python
from .model import Model

class UserModel(Model):
    TableName = 'sam-myapp-users'
    GSIs = {
        'emailGSI': 'email',
        'tokenGSI': 'token',
    }
    Fields = [
        ('id', 'str'),
        ('email', 'email', 'readonly'),
        ('username', 'str', 'required'),
        ('isAdmin', 'bool'),
        ('groups', 'list'),
        ('createdAt', 'timestamp', 'auto'),
    ]
```

A model defines three things:

| Attribute | Meaning |
|---|---|
| `TableName` | The name of the DynamoDB table. |
| `GSIs` | The table's global secondary indexes, as `{index name: attribute the index is keyed on}`. Use `{}` if there are none. |
| `Fields` | The list of fields. The **first field is the table's key**. |

### Methods every model gets

The `Model` base class turns these into ready-to-use class methods, so a new model needs no data-access code:

| Method | What it does |
|---|---|
| `get(key)` | Read one item by its key, or `None`. |
| `get_by_index(index, value)` | The first item that matches a value on an index (for example a user by email), or `None`. |
| `query(index, value, asc, limit, start_key)` | All items that match a value on an index, with paging. |
| `scan(limit, start_key)` | Read the table in pages. |
| `create(data)` | Insert an item. A key is generated (a UUID) if you don't give one, and it fails if the key already exists. |
| `update(key, updates)` | Change fields of an item. Only fields listed in `Fields` are changed, and never the key. |
| `delete(key)` | Delete an item. |

A model can override these or add its own rules. `UserModel`, for example, hashes the password in `create`, rejects a duplicate email, and adds `auth_user` and token handling.

## Fields

A field is a tuple: `(name, type, modifier, ...)`.

```python
('username', 'str', 'required')
```

If the type is left out, the field is treated as `obj`.

### Types

| Type | Value | Shown in the admin UI as |
|---|---|---|
| `str` | text | one-line text box |
| `text` | long text | multi-line text box |
| `email` | email address | text box that must hold an email |
| `password` | a password | a "new password" box when creating and a **Change password** button when editing. Your model code must hash it. |
| `bool` | true or false | checkbox |
| `int` | whole number | number box |
| `float` | decimal number | number box |
| `timestamp` | seconds since 1970 (epoch seconds) | a number box, or a readable date when the field is read-only |
| `enum` | one of a fixed set | drop-down list (with an empty first choice). Give the choices as a list after the type, for example `('status', 'enum', ['draft', 'published'])`, or as dicts with a `value` and a `label` to show a different text. |
| `list` | a list of strings | editor for a list of strings |
| `obj` | anything else (a dict, nested data, mixed values) | JSON editor |

### Modifiers

Modifiers follow the type and can be combined.

| Modifier | Effect in the admin UI |
|---|---|
| `readonly` | The value is shown but can't be edited. |
| `hidden` | The field isn't shown at all (not in the table, not on the item page). Put it first among the modifiers. Use it for secrets such as a login token. |
| `auto` | The backend fills the value in by itself. It isn't asked for when you create an item, and is shown read-only afterwards. For example `createdAt`, which `UserModel` sets. |
| `required` | The field must have a value before the form can be saved. Only works on `str` fields. |

!!! note
    Types and modifiers mostly affect only the admin UI. The backend does **not** validate them: it will store a string in an `int` field, and `auto`, `readonly` and `required` don't make the backend fill in, protect or demand anything. Checks that must always hold, like a valid email, a password length or a unique email, belong in your model or controller code, as `UserModel.create` does. The one thing the backend does enforce is the list of names: only attributes named in `Fields` are saved by `create` and `update`, and `update` never changes the key.

## The table in `template.yaml`

Each model needs a matching DynamoDB table in `template.yaml`, with the same table name and the same indexes. This is the table for the model above:

```yaml
  UsersTable:
    Type: AWS::DynamoDB::Table
    Properties:
      TableName: "sam-myapp-users"          # same as TableName in the model
      BillingMode: PAY_PER_REQUEST
      AttributeDefinitions:                  # only the key and index attributes
        - AttributeName: "id"
          AttributeType: "S"
        - AttributeName: "email"
          AttributeType: "S"
        - AttributeName: "token"
          AttributeType: "S"
      KeySchema:
        - AttributeName: "id"                # the first field of the model
          KeyType: "HASH"
      GlobalSecondaryIndexes:                # the same indexes as GSIs in the model
        - IndexName: "emailGSI"
          KeySchema:
            - AttributeName: "email"
              KeyType: "HASH"
          Projection:
            ProjectionType: "ALL"
        - IndexName: "tokenGSI"
          KeySchema:
            - AttributeName: "token"
              KeyType: "HASH"
          Projection:
            ProjectionType: "ALL"
```

Keep these in step with the model:

- `TableName` is the same in both places, and the key attribute is the model's first field.
- Every entry of `GSIs` has a global secondary index with that index name, keyed on that attribute. Use `ProjectionType: "ALL"` so queries on the index return whole items, which is what the models expect.
- Only the key and index attributes are declared in `AttributeDefinitions`. The other fields need no declaration, which is why adding a field needs no migration: add it to `Fields` and start writing it.
- Give the Lambda permission to use the new table, by adding its ARN (and `/index/*`) to the DynamoDB statement of the app's policy in `template.yaml`.

## Adding a model

1. Create the model class in `backend/app/models/`.
2. Add the matching table to `template.yaml` and the table's ARN to the function's permissions.
3. To browse and edit it in the DB admin explorer, add it to `AdminModels` in `admin_controller.py`:

    ```python
    AdminModels = [
        ('user', UserModel),
        ('post', PostModel),
    ]
    ```

4. Run `sam build && sam deploy` to create the table.
