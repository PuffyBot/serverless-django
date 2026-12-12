# Admin Page

The admin page is a built-in data explorer for admins and developers. It lets you browse, search, create, edit and delete the items in your DynamoDB tables right from your web app, without opening the AWS console.

Open your app, sign in as an admin, click the tools icon in the header and choose **Admin**. The page is at `/admin`. Anyone who is not an admin can't use it: the pages show nothing to them, and the APIs behind it reject their requests.

!!! warning
    The admin page reads and writes the real data of the table, and changes are immediate. This is also true when you run the app locally, because the local app uses the same cloud table. See [Local Run](../get-started/local-run.md).

## Tables

`/admin` lists the tables of your data models, each with its table name and an item count. Click a table to open it. The count is DynamoDB's own estimate, which it refreshes about every six hours, so it can lag behind recent changes.

## Browse and search a table

`/admin/table/<model>` shows the items of one table.

- **Scan** reads the table 100 items at a time. Click **Continue** to load the next 100; the button reads **The end** when there is nothing more.
- **Query by ...** appears once for every index of the model. Choose it, type the exact value (for example an email address, for the `emailGSI` index) and click **Query**. This is much faster than scanning a big table.
- Click a column heading to sort the items that are loaded, and click it again to reverse the order.
- The columns are the fields that fit in a table cell: text, email, enum, boolean, number and timestamp fields (shown as readable dates). Long text, lists, JSON objects, passwords and `hidden` fields are left out. Click the first column's value to open the item.
- **New** creates an item.

## View, edit and create an item

`/admin/item/<model>/<key>` shows one item as a form. The form is built from the model's `Fields`, so each type gets its own control: checkboxes for booleans, drop-downs for enums, a JSON editor for objects, and so on. See [Data Model](data-model.md) for the types and modifiers.

- **Save** sends only the fields you changed. It stays disabled while nothing has changed or a required field is empty. **Reset** drops your edits.
- Read-only and automatic fields are shown but can't be edited, and the key can never be changed.
- **Delete** asks for confirmation, and is only enabled when there are no unsaved changes.
- For a password field, the form shows a **Change password** button, and a new-password box when you create an item.
- `/admin/item/<model>/new` creates an item. The key is generated for you, and `auto` fields are left to the backend.

## How it works

The pages are Vue components in `frontend/src/components/admin/`. The routes are in `frontend/src/router/index.js`, and the data comes from admin APIs in `backend/app/controllers/admin_controller.py`. Every one of them is protected with `@admin_required`:

| API | Used for |
|---|---|
| `GET /api/admin/get-tables` | The list of tables on `/admin` |
| `GET /api/admin/get-table/:model_name` | A table's name, indexes, fields and item count |
| `POST /api/admin/:model_name/scan-items` | **Scan**, with a page size and the key to continue from |
| `POST /api/admin/:model_name/query-items` | **Query by ...** on an index |
| `GET /api/admin/:model_name/get-item/:id` | Open an item |
| `POST /api/admin/:model_name/create-item` | Create an item |
| `POST /api/admin/:model_name/update-item/:id` | Save the changed fields |
| `POST /api/admin/:model_name/delete-item/:id` | Delete an item |

`:model_name` is the name you give the model in `AdminModels` (for example `user`), and the controllers pass the work to the model class (`get`, `query`, `scan`, `create`, `update`, `delete`). You can try these APIs yourself with the [API invoker](api-invoker.md).

## Show a new table in the admin page

Only the models listed in `AdminModels` in `admin_controller.py` show up. To add a table or data model to the admin page, create the model class and its table (see [Data Model](data-model.md)), then add it to the list:

```python
AdminModels = [
    ('user', UserModel),
    ('post', PostModel),      # the name is used in the URLs: /admin/table/post
]
```

Deploy the backend with `sam build && sam deploy` (or restart `sam local start-api` when running locally). The new table appears on `/admin` with its fields, indexes and item count, and no frontend changes are needed.
