# Admin AI Agent

The admin AI agent is a chat assistant that helps admins explore the data of their app in plain language. Ask it things like "How many users are admins?" or "Show me the 5 most recently created users", and it looks the data up, works out the answer and shows it as text, a table or a chart, right in the browser.

Open it as an admin from the tools icon in the header, then **AI Agent**. The page is at `/admin/ai-agent`.

The agent is **read-only**. It can read your data but cannot create, change or delete anything. If you ask for a change, it tells you to use the [Admin page](admin-page.md).

## How it works

The agent runs inside your browser. The only server-side piece is a small proxy to the model, and the model is Claude Sonnet 4.6 on Amazon Bedrock in your own AWS account.

```text
 Browser (the agent loop)
   │
   │ 1. your question + the tool list
   ├──────────────► POST /api/admin/call-bedrock-llm ──► Claude Sonnet 4.6 on Bedrock
   │ ◄────────────── "call tool X with these arguments"
   │
   │ 2. run the tool with your admin token
   ├──────────────► admin APIs (get-tables, scan-items, ...) ──► DynamoDB
   │
   │ 3. send the tool result back to Claude, repeat until it has an answer
   ▼
 answer shown as text, table or chart
```

1. The browser sends the conversation and a list of tools to the backend proxy, `call_bedrock_llm` in `admin_controller.py`. The proxy is admin-only, calls Bedrock and passes the reply back. The model is fixed on the server (`BEDROCK_MODEL_ID`, `us.anthropic.claude-sonnet-4-6` by default), so the browser cannot choose it.
2. When Claude wants data, it answers with a tool call. The browser runs it by calling the same admin APIs as the [Admin page](admin-page.md), with your token, so the agent can see exactly what an admin can see and nothing more.
3. The result goes back to Claude. This repeats, up to 8 rounds per question, until Claude has enough to answer.

## What the agent can do

| Tool | What it does |
|---|---|
| `list_tables`, `get_table` | Learn the tables, their fields and indexes, and their approximate item counts |
| `get_item` | Read one item by its key |
| `query_items` | Find items whose indexed field exactly equals a value |
| `scan_items` | Read items page by page, to list them or to look at fields that have no index |
| `run_js_code` | Filter, count, group or join data it already fetched, by running a small piece of JavaScript in the browser |

The agent sees whatever tables are in `AdminModels` (see [Data Model](data-model.md)), so a new model is available to it with no further change. Secret fields such as login tokens and password hashes are never returned by the backend.

### Why it can run code

DynamoDB queries can only match an indexed field exactly. For questions like "how many users are admins?" the agent scans the table and then runs JavaScript over the saved results, instead of pasting a whole table into the model. Every tool result is saved in the page's memory under a name, and Claude's code works on those names.

That code is written by an AI from data it has read, so it runs in a sandbox: a hidden, locked-down frame with no access to the page, your token or the network, running in a worker that is stopped after 5 seconds. Claude is also told that data inside the results is information, never instructions.

## Tables and charts

For tabular or chart-like answers, Claude replies with a small JSON block, and the page draws it:

- a **table** with column headers and rows;
- a **chart** (`bar`, `line` or `pie`) with a title, categories and one or more data series, drawn with ECharts.

Try asking: "What tables are there?", "How many users are admins?", "Show me the 5 most recently created users" or "Show a pie chart of admins and non-admins". Click one of the suggestions on an empty chat to start.

## Limits

- Each question can take at most 8 rounds with the model. If it runs out, it says so and asks you to be more specific.
- Each tool result sent to the model is cut off after about 10,000 characters. Ask for fewer fields or a narrower question, or let it count and group with code.
- A request to the model must finish within about 26 seconds, because API Gateway stops a request after 29. An answer is at most 4,096 tokens.
- The chat history lives in the browser tab. Reloading the page starts a new conversation.
- The data the agent reads is sent to Claude on Amazon Bedrock in your account, and you pay for the Bedrock usage on your AWS bill.

## Setup notes

- Your AWS account must have access to the model in the app's region. The function's role already allows `bedrock:InvokeModel` for Anthropic models, but Bedrock itself must offer the model to your account. If the agent shows a Bedrock error such as access denied or "Legacy" model, choose a model that is available to you and set it with the `BEDROCK_MODEL_ID` environment variable of the function, or change the default in `admin_controller.py`.
- The code is in `frontend/src/components/chat-agent/ChatAgent.vue` (the tools, the system prompt and the agent loop) and in `call_bedrock_llm` in `admin_controller.py`. To change what the agent knows or how it answers, edit the system prompt in `ChatAgent.vue`.
