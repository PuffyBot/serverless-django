import json
import os
import re
import secrets
from decimal import Decimal
import requests
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ReadTimeoutError, ConnectTimeoutError

from ..my_http import MyError, admin_required
from ..models.user_model import UserModel
from ..services import dynamo_service

STACK_NAME = 'sam-example'
REPO_NAME = 'serverless-django'
LAUNCHER_NAME = 'dev-box-launcher'
DEV_BOX_AMI_ID = 'ami-0d36e3b3bcaacca44'

BEDROCK_MODEL_ID = os.environ.get('BEDROCK_MODEL_ID', 'us.anthropic.claude-sonnet-4-6')
BEDROCK_REGION = os.environ.get('BEDROCK_REGION') or os.environ.get('AWS_REGION') or 'us-west-2'
BEDROCK_MAX_TOKENS = 4096

_bedrock_client = None

AdminModels = [
    ('user', UserModel),
]

def get_model_class(model_name):
    for model in AdminModels:
        if model[0] == model_name:
            return model[1]
    raise MyError('No such model: ' + model_name, 404)

@admin_required
def get_admin_tables(req):
    tables = []
    for model in AdminModels:
        table = dynamo_service.get_table(model[1].TableName)
        table.reload()
        tables.append({
            'modelName': model[0],
            'tableName': model[1].TableName,
            'indexes': model[1].GSIs,
            'fields': model[1].Fields,
            'metadata': {
                'arn': table.table_arn,
                'itemCount': table.item_count,
                'creationDateTime': table.creation_date_time.timestamp(),
            },
        })
    return tables

@admin_required
def get_admin_table(req, model_name):
    for model in AdminModels:
        if model[0] == model_name:
            table = dynamo_service.get_table(model[1].TableName)
            table.reload()
            return {
                'modelName': model[0],
                'tableName': model[1].TableName,
                'indexes': model[1].GSIs,
                'fields': model[1].Fields,
                'metadata': {
                    'arn': table.table_arn,
                    'itemCount': table.item_count,
                    'creationDateTime': table.creation_date_time.timestamp(),
                },
            }
    raise MyError('Cannot find table: ' + model_name, 400)

@admin_required
def get_item(req, model_name, id):
    ModelClass = get_model_class(model_name)
    item = ModelClass.get(id)
    if item is None:
        raise MyError('Item not found: ' + model_name + ' ' + id, 404)
    return item.data

@admin_required
def query_items(req, model_name):
    ModelClass = get_model_class(model_name)
    data = req.body
    index_name = data.get('indexName')
    index_value = data.get('indexValue')
    asc = data.get('asc', True)
    limit = data.get('limit')
    start_key = data.get('startKey')
    result = ModelClass.query(index_name, index_value, asc=asc, limit=limit, start_key=start_key)
    result['items'] = [i.data for i in result['items']]
    return result

@admin_required
def scan_items(req, model_name):
    ModelClass = get_model_class(model_name)
    data = req.body
    result = ModelClass.scan(limit=data.get('limit'), start_key=data.get('startKey'))
    result['items'] = [i.data for i in result['items']]
    return result

@admin_required
def create_item(req, model_name):
    ModelClass = get_model_class(model_name)
    item = ModelClass.create(req.body)
    return item.data

@admin_required
def update_item(req, model_name, id):
    ModelClass = get_model_class(model_name)
    item = ModelClass.update(id, req.body)
    return item.data

@admin_required
def delete_item(req, model_name, id):
    ModelClass = get_model_class(model_name)
    ModelClass.delete(id)
    return {'ok': True}

def _get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client(
            'bedrock-runtime',
            region_name=BEDROCK_REGION,
            # API Gateway cuts requests off at 29s, so fail before that and
            # don't retry (a retry would always exceed it).
            config=Config(connect_timeout=3, read_timeout=26, retries={'total_max_attempts': 1}),
        )
    return _bedrock_client


def _json_default(value):
    # req.body is parsed with parse_float=Decimal, so numbers in messages
    # (e.g. tool inputs) arrive as Decimal, which json can't serialize.
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError('Not JSON serializable: ' + type(value).__name__)


# Bedrock error code -> HTTP status returned to the browser.
_BEDROCK_ERROR_STATUS = {
    'ValidationException': 400,
    'ThrottlingException': 429,
    'ServiceQuotaExceededException': 429,
    'ModelTimeoutException': 504,
}


@admin_required
def call_bedrock_llm(req):
    """Proxy one Anthropic Messages API turn to Claude on Bedrock (InvokeModel).

    Body: {"messages": [...], "system": "..." (optional), "tools": [...] (optional),
           "max_tokens": N (optional, capped at BEDROCK_MAX_TOKENS)}
    Returns Bedrock's response unchanged (id, content, stop_reason, usage, ...),
    which is the same shape as api.anthropic.com/v1/messages.
    The model is fixed server-side; clients can't choose it.
    """
    data = req.body if isinstance(req.body, dict) else None
    if data is None:
        raise MyError('Request body must be a JSON object', 400)

    messages = data.get('messages')
    if not isinstance(messages, list) or not messages:
        raise MyError('messages must be a non-empty list', 400)

    payload = {
        'anthropic_version': 'bedrock-2023-05-31',
        'max_tokens': BEDROCK_MAX_TOKENS,
        'messages': messages,
    }

    system = data.get('system')
    if system is not None:
        if not isinstance(system, (str, list)):
            raise MyError('system must be a string or a list of content blocks', 400)
        payload['system'] = system

    tools = data.get('tools')
    if tools is not None:
        if not isinstance(tools, list):
            raise MyError('tools must be a list', 400)
        if tools:
            payload['tools'] = tools

    max_tokens = data.get('max_tokens')
    if max_tokens is not None:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, (int, Decimal)) or max_tokens < 1:
            raise MyError('max_tokens must be a positive integer', 400)
        payload['max_tokens'] = min(int(max_tokens), BEDROCK_MAX_TOKENS)

    try:
        resp = _get_bedrock_client().invoke_model(
            modelId=BEDROCK_MODEL_ID,
            contentType='application/json',
            accept='application/json',
            body=json.dumps(payload, default=_json_default),
        )
    except ClientError as e:
        code = e.response.get('Error', {}).get('Code', 'Unknown')
        message = e.response.get('Error', {}).get('Message', '')
        print('Bedrock error: %s: %s' % (code, message))
        raise MyError('Bedrock %s: %s' % (code, message), _BEDROCK_ERROR_STATUS.get(code, 502))
    except (ReadTimeoutError, ConnectTimeoutError):
        raise MyError('Bedrock request timed out; try a shorter or more specific question', 504)

    return json.loads(resp['body'].read())

@admin_required
def get_dev_box_info(req):
    user = req.user
    return user.devBox

@admin_required
def update_dev_box_info(req):
    user = req.user
    dev_box_info = user.devBox if user.devBox else {}
    dev_box_info = {**dev_box_info, **req.body}
    UserModel.update(user.id, {'devBox': dev_box_info})
    return dev_box_info

@admin_required
def get_dev_box_status(req):
    data = {
        'devBoxStateMachine': None,
        'gitBucketName': None,
        'repo': REPO_NAME,
        'gitRemoteReady': False,
    }
    launcher_outputs = get_launcher_outputs(LAUNCHER_NAME)
    if launcher_outputs:
        data['devBoxStateMachine'] = launcher_outputs.get('DevBoxStateMachineArn')
        git_bucket_name = launcher_outputs.get('GitBucketName')
        if git_bucket_name:
            data['gitBucketName'] = git_bucket_name
            data['gitRemoteReady'] = is_git_remote_ready(git_bucket_name, REPO_NAME)

    user = req.user
    if not user.devBox:
        return data

    data = {**user.devBox, **data}

    # The box's address is stored by update_dev_box_info. Only send the token over https.
    url = user.devBox.get('url')
    if not isinstance(url, str) or not url.startswith('https://'):
        return data
    try:
        resp = requests.post(url.rstrip('/') + '/dev-box/status',
                             json={'token': user.token, 'repo': REPO_NAME}, timeout=10)
        if resp.status_code != 200:
            return data
        return {**resp.json(), **data}
    except (requests.RequestException, ValueError):
        # The box is starting, shutting down, or gone: report what we know without it.
        return data

# Stack states in which the stack's outputs describe a deployed launcher.
_USABLE_STACK_STATUSES = {
    'CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UPDATE_COMPLETE_CLEANUP_IN_PROGRESS', 'UPDATE_IN_PROGRESS',
    'UPDATE_ROLLBACK_COMPLETE', 'UPDATE_ROLLBACK_IN_PROGRESS', 'IMPORT_COMPLETE',
}
# API Gateway cuts requests off at 29s, and this endpoint makes several calls: keep each one short.
_AWS_CALL_CONFIG = Config(connect_timeout=3, read_timeout=5, retries={'total_max_attempts': 2})
_cfn_client = None
_s3_client = None


def _get_cfn_client():
    global _cfn_client
    if _cfn_client is None:
        _cfn_client = boto3.client('cloudformation', config=_AWS_CALL_CONFIG)  # the function's own region
    return _cfn_client


def _get_s3_client():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client('s3', config=_AWS_CALL_CONFIG)
    return _s3_client


def get_launcher_outputs(launcher_name):
    """Outputs of the launcher stack in this region as {OutputKey: OutputValue}, or None if it is not deployed."""
    try:
        stacks = _get_cfn_client().describe_stacks(StackName=launcher_name)['Stacks']
    except ClientError as e:
        error = e.response.get('Error', {})
        if error.get('Code') == 'ValidationError' and 'does not exist' in error.get('Message', ''):
            return None
        print('CloudFormation error: %s: %s' % (error.get('Code'), error.get('Message')))
        raise MyError('Cannot read the %s stack: %s' % (launcher_name, error.get('Code', 'Unknown')), 502)
    except BotoCoreError as e:
        print('CloudFormation call failed: %r' % e)
        raise MyError('Cannot read the %s stack: request failed' % launcher_name, 504)
    if not stacks or stacks[0].get('StackStatus') not in _USABLE_STACK_STATUSES:
        return None
    return {o['OutputKey']: o['OutputValue'] for o in stacks[0].get('Outputs', [])}


def is_git_remote_ready(git_bucket, repo):
    """True once the repo has been pushed to the git bucket.

    git-remote-s3 stores each branch as <repo>/<ref>/<sha>.bundle, so a bundle under refs/heads/ means a push has finished.
    """
    try:
        resp = _get_s3_client().list_objects_v2(Bucket=git_bucket, Prefix=repo + '/refs/heads/', MaxKeys=1000)
    except ClientError as e:
        error = e.response.get('Error', {})
        if error.get('Code') == 'NoSuchBucket':
            return False
        print('S3 error: %s: %s' % (error.get('Code'), error.get('Message')))
        raise MyError('Cannot check the git bucket: %s' % error.get('Code', 'Unknown'), 502)
    except BotoCoreError as e:
        print('S3 call failed: %r' % e)
        raise MyError('Cannot check the git bucket: request failed', 504)
    return any(item['Key'].endswith('.bundle') for item in resp.get('Contents', []))

# Same pattern the launcher's Lambdas accept for prodApiServer, so a bad value fails here and not halfway
# through provisioning (after the Elastic IP has been allocated).
_API_SERVER_RE = re.compile(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?')
_sfn_client = None


def _get_sfn_client():
    global _sfn_client
    if _sfn_client is None:
        _sfn_client = boto3.client('stepfunctions', config=_AWS_CALL_CONFIG)
    return _sfn_client


def _ensure_no_active_dev_box(dev_box):
    """409 unless the user has no dev box, or the previous launch is over (finished, failed or terminated)."""
    status = dev_box.get('status')
    if status in ('Ready', 'Terminating'):
        raise MyError('A dev box already exists (%s); terminate it first' % status, 409)
    if status not in ('Launching', 'Setting up'):
        return
    execution_arn = dev_box.get('executionArn')
    if not execution_arn:
        raise MyError('A dev box is already being launched', 409)
    try:
        state = _get_sfn_client().describe_execution(executionArn=execution_arn)['status']
    except ClientError as e:
        error = e.response.get('Error', {})
        if error.get('Code') == 'ExecutionDoesNotExist':
            return  # history expired: nothing is running
        print('Step Functions error: %s: %s' % (error.get('Code'), error.get('Message')))
        raise MyError('Cannot check the previous launch: %s' % error.get('Code', 'Unknown'), 502)
    except BotoCoreError as e:
        print('Step Functions call failed: %r' % e)
        raise MyError('Cannot check the previous launch: request failed', 504)
    if state == 'RUNNING':
        raise MyError('A dev box is already being launched', 409)
    # FAILED / TIMED_OUT / ABORTED: the old launch is dead, so allow a new one


@admin_required
def launch_dev_box(req):
    """Start the launcher state machine for the caller. Body: {"apiServer": "https://..."} (this API's own URL)."""
    data = req.body if isinstance(req.body, dict) else {}
    api_server = data.get('apiServer')
    if not isinstance(api_server, str) or not _API_SERVER_RE.fullmatch(api_server):
        raise MyError('Request body must have apiServer, an https:// URL', 400)

    user = req.user
    current = user.devBox or {}
    _ensure_no_active_dev_box(current)

    outputs = get_launcher_outputs(LAUNCHER_NAME)
    state_machine = (outputs or {}).get('DevBoxStateMachineArn')
    if not state_machine:
        raise MyError('The %s stack is not deployed in this region' % LAUNCHER_NAME, 409)
    git_bucket = outputs.get('GitBucketName')
    if not git_bucket or not is_git_remote_ready(git_bucket, REPO_NAME):
        raise MyError('The repo has not been pushed to the git bucket yet (run git-push-s3.py)', 409)

    execution_input = {
        'name': REPO_NAME + '-dev-box',
        'amiId': DEV_BOX_AMI_ID,
        'token': user.token,
        'repo': REPO_NAME,
        'stack': STACK_NAME,
        'prodApiServer': api_server,
    }
    try:
        started = _get_sfn_client().start_execution(stateMachineArn=state_machine, input=json.dumps(execution_input))
    except ClientError as e:
        error = e.response.get('Error', {})
        print('Step Functions error: %s: %s' % (error.get('Code'), error.get('Message')))
        raise MyError('Cannot start the launcher: %s' % error.get('Code', 'Unknown'), 502)
    except BotoCoreError as e:
        print('Step Functions call failed: %r' % e)
        raise MyError('Cannot start the launcher: request failed', 504)

    # The launcher fills in url and instanceId and moves the status on as it progresses (update_dev_box_info).
    dev_box_info = {**current, 'status': 'Launching', 'url': None, 'instanceId': None,
                    'executionArn': started['executionArn']}
    UserModel.update(user.id, {'devBox': dev_box_info})
    return dev_box_info

_lambda_client = None


def _get_lambda_client():
    global _lambda_client
    if _lambda_client is None:
        _lambda_client = boto3.client('lambda', config=_AWS_CALL_CONFIG)
    return _lambda_client


@admin_required
def terminate_dev_box(req):
    """Start tearing down the caller's dev box and return right away; the teardown runs in the background.

    Body: {"apiServer": "https://..."} (this API's own URL). Returns {"ok": True} once the teardown Lambda
    has been invoked, otherwise {"ok": False, "error": "..."}. The Lambda reports progress itself by posting
    "Terminating" and then "Terminated" to update-dev-box-info.
    """
    data = req.body if isinstance(req.body, dict) else {}
    api_server = data.get('apiServer')
    if not isinstance(api_server, str) or not _API_SERVER_RE.fullmatch(api_server):
        raise MyError('Request body must have apiServer, an https:// URL', 400)

    user = req.user
    dev_box = user.devBox or {}
    instance_id = dev_box.get('instanceId')
    if not instance_id:
        return {'ok': False, 'error': 'There is no dev box instance to terminate'}
    if dev_box.get('status') in ('Terminating', 'Terminated'):
        return {'ok': False, 'error': 'The dev box is already %s' % dev_box['status'].lower()}

    try:
        outputs = get_launcher_outputs(LAUNCHER_NAME)
    except MyError as e:
        return {'ok': False, 'error': str(e)}
    function_arn = (outputs or {}).get('DevBoxTearDownFunctionArn')
    if not function_arn:
        return {'ok': False, 'error': 'The %s stack is not deployed in this region' % LAUNCHER_NAME}

    # A launch that is still running would keep polling the box and could overwrite the status afterwards.
    execution_arn = dev_box.get('executionArn')
    if execution_arn and dev_box.get('status') in ('Launching', 'Setting up'):
        try:
            _get_sfn_client().stop_execution(executionArn=execution_arn, cause='Dev box terminated by the user')
        except (ClientError, BotoCoreError) as e:
            print('Could not stop execution %s: %r' % (execution_arn, e))  # already finished, or gone: fine

    payload = {
        'token': user.token,
        'prodApiServer': api_server,
        'instanceId': instance_id,
        'devBoxUrl': dev_box.get('url') or '',
        'roleArn': dev_box.get('roleArn') or None,   # the box's own IAM role, deleted along with it
    }
    try:
        # InvocationType=Event: queue it and return; the teardown takes minutes (it waits for the instance to stop).
        _get_lambda_client().invoke(FunctionName=function_arn, InvocationType='Event',
                                    Payload=json.dumps(payload).encode('utf-8'))
    except ClientError as e:
        error = e.response.get('Error', {})
        print('Lambda invoke error: %s: %s' % (error.get('Code'), error.get('Message')))
        return {'ok': False, 'error': 'Cannot start the teardown: %s' % error.get('Code', 'Unknown')}
    except BotoCoreError as e:
        print('Lambda invoke failed: %r' % e)
        return {'ok': False, 'error': 'Cannot start the teardown: request failed'}
    return {'ok': True}

EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

@admin_required
def create_and_invite_user(req):
    """Body: {email, username?, groups?, isAdmin?}. Create the user with a random password no one knows, and
    email them an invite link (valid 3 days) to set their own. Returns {user, invited}; `invited` is False with
    an `error` when the user was created but the email could not be sent (409 if the email already has a user)."""
    body = req.body if isinstance(req.body, dict) else {}
    email = body.get('email')
    if not isinstance(email, str) or not EMAIL_PATTERN.match(email.strip()):
        raise MyError('A valid email is required', 400)
    email = email.strip()
    username = body.get('username')
    if username is None or (isinstance(username, str) and not username.strip()):
        username = email.split('@', 1)[0]
    if not isinstance(username, str):
        raise MyError('username must be a string', 400)
    groups = body.get('groups', [])
    if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
        raise MyError('groups must be a list of strings', 400)
    is_admin = body.get('isAdmin', False)
    if not isinstance(is_admin, bool):
        raise MyError('isAdmin must be true or false', 400)

    user = UserModel.create({
        'email': email,
        'username': username.strip(),
        'groups': groups,
        'isAdmin': is_admin,
        # UserModel.create needs a password; the user sets their own from the invite link.
        'password': secrets.token_urlsafe(32),
    })
    try:
        invited = user.send_reset_password(invite=True)
    except Exception as e:
        print('Invite email failed: %r' % e)
        return {'user': user.to_json(), 'invited': False, 'error': 'The user was created, but the invite email failed'}
    return {'user': user.to_json(), 'invited': invited}

@admin_required
def send_user_invitation(req):
    """Body: {id} or {email} of an existing user. Email them an invite link (valid 3 days) to set their password,
    for example when the first invite failed or expired. A link already sent keeps working: it has the same key.
    Returns {invited}; False with an `error` when one was sent too recently (see RESET_EMAIL_INTERVAL and
    RESET_EMAILS_PER_DAY in user_model) or the email could not be sent."""
    body = req.body if isinstance(req.body, dict) else {}
    user_id = body.get('id')
    email = body.get('email')
    if isinstance(user_id, str) and user_id:
        user = UserModel.get(user_id)
    elif isinstance(email, str) and email.strip():
        user = UserModel.get_by_email(email.strip())
    else:
        raise MyError('id or email is required', 400)
    if not user:
        raise MyError('No such user', 404)
    try:
        invited = user.send_reset_password(invite=True)
    except Exception as e:
        print('Invite email failed: %r' % e)
        return {'invited': False, 'error': 'The invite email could not be sent'}
    if not invited:
        return {'invited': False, 'error': 'An email was sent to this user too recently; try again later'}
    return {'invited': True}

AdminRoutes = [
    ('GET', '/api/admin/get-tables', get_admin_tables),
    ('GET', '/api/admin/get-table/:model_name', get_admin_table),
    ('GET', '/api/admin/:model_name/get-item/:id', get_item),
    ('POST', '/api/admin/:model_name/query-items', query_items),
    ('POST', '/api/admin/:model_name/scan-items', scan_items),
    ('POST', '/api/admin/:model_name/create-item', create_item),
    ('POST', '/api/admin/:model_name/update-item/:id', update_item),
    ('POST', '/api/admin/:model_name/delete-item/:id', delete_item),
    ('POST', '/api/admin/call-bedrock-llm', call_bedrock_llm),
    ('GET', '/api/admin/get-dev-box-info', get_dev_box_info),
    ('POST', '/api/admin/update-dev-box-info', update_dev_box_info),
    ('GET', '/api/admin/get-dev-box-status', get_dev_box_status),
    ('POST', '/api/admin/launch-dev-box', launch_dev_box),
    ('POST', '/api/admin/terminate-dev-box', terminate_dev_box),
    ('POST', '/api/admin/create-and-invite-user', create_and_invite_user),
    ('POST', '/api/admin/send-user-invitation', send_user_invitation),
]
