# app-launcher

A SAM application with one Step Functions state machine, `app-launcher`, that runs the dev box of a studio
app. The studio (`studio-portal`) starts it; the machine calls the studio's HTTP API and the dev box server, and
uses EC2 and IAM to create and remove the boxes.

The code is in `src/handler.py` (one function per step) and `src/user-data.sh` (the box's first-boot script).

## Input

`{action, name, amiId, token, repo, prodApiServer, email, subscriptionId, appId, s3Bucket, githubSource}`

| action           | what it does |
|------------------|--------------|
| `launchDevBox`   | create the box, wait for it to serve, set it up for the existing app |
| `initApp`        | create the box, wait for it to serve, create and deploy a new app on it, wait until the app is Ready or Failed |
| `tearDownDevBox` | tear the box down (needs only `action, token, prodApiServer, subscriptionId, appId`) |
| `deleteApp`      | delete the app on its box (launching one first if there is none), then tear the box down |

For `launchDevBox`, `initApp` and `deleteApp` all keys must be present; `email` and `githubSource` may be `null`
unless the action is `initApp`.

The token goes through the execution history, so limit who may read executions of this state machine.

## Deploy

```
sam build && sam deploy
```

The stack is `app-launcher` in `us-east-1` (see `samconfig.toml`). Parameters: `InstanceType`, `VolumeSizeGb`,
`ModelId`. The state machine's name is fixed (`app-launcher`): `studio-portal` builds the ARN from it with its
`DevBoxStateMachineName` parameter, so the two stacks need no link between them. Deploy this stack first, then
`studio-portal`.

## Starting it from the studio portal, in this or another account

The stack makes a role, `app-launcher-trigger-<region>`, that may only start this state machine. Its trust policy
names the studio account (parameter `StudioAccountId`, default `669591254644`) and is narrowed to the studio's Lambda
role by name (`StudioRoleNamePattern`, default `studio-portal-MyAppFunctionRole-*`). So the stack can be deployed in
any number of accounts and regions, and one studio Lambda starts executions in any of them:

1. call `sts:AssumeRole` on `arn:aws:iam::<account>:role/app-launcher-trigger-<region>`;
2. with those credentials, call `states:StartExecution` on
   `arn:aws:states:<region>:<account>:stateMachine:app-launcher`.

The studio's Lambda role also needs `sts:AssumeRole` on those role ARNs in its own policy. The role has a fixed
name, so deploying needs `CAPABILITY_NAMED_IAM` (set in `samconfig.toml`).
