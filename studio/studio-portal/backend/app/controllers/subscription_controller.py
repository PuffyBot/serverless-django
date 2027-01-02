import os, json, re, time, uuid
from urllib.parse import urlsplit
import boto3

from ..models.app_model import AppModel, APP_STATUSES
from ..models.subscription_model import SubscriptionModel
from ..models.payment_model import PaymentModel
from ..my_http import MyError, user_required


MAX_URL_LENGTH = 2048
MAX_DEV_BOX_STATUS_LENGTH = 100
MAX_INIT_PASSWORD_LENGTH = 128
# What create-app.py and the dev box launcher accept: sam-<lowercase name>, and at most 24 characters after sam-
APP_NAME = re.compile(r'^sam-[a-z][a-z0-9]*(-[a-z0-9]+)*$')
MAX_APP_NAME_LENGTH = len('sam-') + 24
# EC2 instance ids: i- and 8 hex digits (older instances) or 17 (current ones)
EC2_INSTANCE_ID = re.compile(r'^i-(?:[0-9a-f]{8}|[0-9a-f]{17})$')

AMI_MAP = {
    'us-east-1': 'ami-0f8bf4ca7ba23133b',
}

# The app-launcher stack names its role and its state machine the same way everywhere (see its template), so both
# ARNs follow from the account and the region.
LAUNCHER_ROLE_NAME = 'app-launcher-trigger-{region}'
LAUNCHER_STATE_MACHINE_NAME = 'app-launcher'
ACCOUNT_ID = re.compile(r'^[0-9]{12}$')
REGION_NAME = re.compile(r'^[a-z]{2}(-[a-z]+)+-[0-9]$')
ASSUME_ROLE_SECONDS = 900   # the shortest IAM allows: the role is only used to start an execution
CREDENTIALS_MARGIN_SECONDS = 60

GITHUB_SOURCE = 'https://github.com/PuffyBot/serverless-django'

ACCOUNT_REGIONS = [
    '669591254644:us-east-1',
]
MAX_APP_PER_REGION = 100
S3_BUCKET_PREFIX = 'serverless-django-studio-git-bucket-'
APP_DOMAIN = os.environ['APP_DOMAIN']

def _https_url(value, name):
    """A cleaned https:// URL, or a 400. Only https is accepted, so a stored URL can never be a javascript:
    link, and the server never calls anything but a web address."""
    if not isinstance(value, str):
        raise MyError(name + ' must be a string', 400)
    value = value.strip()
    parts = urlsplit(value) if len(value) <= MAX_URL_LENGTH else None
    if not parts or parts.scheme != 'https' or not parts.hostname or any(c.isspace() for c in value):
        raise MyError('Invalid ' + name + ': it must be an https:// URL', 400)
    return value


_sfn_clients = {}   # (role ARN, region) -> (Step Functions client, when its credentials run out)


def _unique_execution_name(action, app_id):
    """An execution name for an action an app can do many times (stop its dev box, and so on). Step Functions
    accepts at most 80 characters of letters, digits, - and _; this is at most 15 + 36 + 1 + 12 = 64."""
    return f'{action}-{app_id}-{uuid.uuid4().hex[:12]}'


def _get_state_machine(account, region):
    """The app launcher in an account and region: (ARN of the role to assume, ARN of the state machine). The stack
    names them the same way in every account and region, so they are built, not looked up. Only a well-formed
    account id and region name are accepted, since the ARNs are made from them. Whether the launcher is there is
    found out when its role is assumed."""
    if not isinstance(account, str) or not ACCOUNT_ID.fullmatch(account) \
            or not isinstance(region, str) or not REGION_NAME.fullmatch(region):
        raise MyError(f'Not a valid account and region for an app launcher: {account}, {region}', 500)
    role_arn = f'arn:aws:iam::{account}:role/{LAUNCHER_ROLE_NAME.format(region=region)}'
    state_machine_arn = f'arn:aws:states:{region}:{account}:stateMachine:{LAUNCHER_STATE_MACHINE_NAME}'
    return role_arn, state_machine_arn


def _step_functions_client(role_arn, region):
    """A Step Functions client in `region` that acts as `role_arn`. The role's credentials are kept until they are
    about to run out, so a busy Lambda does not call STS for every execution."""
    key = (role_arn, region)
    cached = _sfn_clients.get(key)
    if cached and cached[1] - time.time() > CREDENTIALS_MARGIN_SECONDS:
        return cached[0]
    creds = boto3.client('sts').assume_role(RoleArn=role_arn, RoleSessionName='studio-portal',
                                            DurationSeconds=ASSUME_ROLE_SECONDS)['Credentials']
    client = boto3.client('stepfunctions', region_name=region,
                          aws_access_key_id=creds['AccessKeyId'],
                          aws_secret_access_key=creds['SecretAccessKey'],
                          aws_session_token=creds['SessionToken'])
    _sfn_clients[key] = (client, creds['Expiration'].timestamp())
    return client


def _start_dev_box_state_machine(name, state_input, account, region):
    """Start an execution of the app launcher's state machine in an account and region: assume the launcher's role
    there, then start the execution with it. `name` makes the execution unique: starting the same name with the
    same input again does nothing new. Returns the execution's ARN.

    The dev box image (amiId) is set here, from AMI_MAP: an image belongs to one region, so it follows the region
    the box is launched in. Any amiId in `state_input` is replaced; the caller's dict is not changed."""
    role_arn, state_machine_arn = _get_state_machine(account, region)
    ami_id = AMI_MAP.get(region)
    if not ami_id:
        raise MyError(f'There is no dev box image for region {region}', 500)
    client = _step_functions_client(role_arn, region)
    return client.start_execution(stateMachineArn=state_machine_arn, name=name,
                                  input=json.dumps({**state_input, 'amiId': ami_id}))['executionArn']


def _get_subscription(sub_id):
    """The subscription, or a 404 (SubscriptionModel.get returns None for an unknown id)."""
    subscription = SubscriptionModel.get(sub_id) if sub_id else None
    if not subscription:
        raise MyError('No such subscription', 404)
    return subscription


@user_required
def get_user_subscriptions(req):
    subscriptions = SubscriptionModel.get_user_subscriptions(req.user.id)
    return [sub.data for sub in subscriptions]

@user_required
def create_subscription(req):
    subscription = SubscriptionModel.create_new(req.user.id)
    return subscription.data

@user_required
def delete_subscription(req):
    user = req.user
    data = req.body if isinstance(req.body, dict) else {}
    if not data.get('subscriptionId'):
        raise MyError('subscriptionId is required', 400)
    subscription = _get_subscription(data['subscriptionId'])
    if user.id != subscription.userId:
        raise MyError('Only owner can delete!', 403)
    if subscription.status != 'Not started':
        raise MyError('Only not-started subscription can be deleted!', 409)
    SubscriptionModel.delete(subscription.id)
    return {'ok': True}

@user_required
def get_subscription(req, sub_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can see!', 403)
    return subscription.data

@user_required
def update_name(req, sub_id):
    body = req.body if isinstance(req.body, dict) else {}
    new_name = body.get('name')
    if not isinstance(new_name, str):
        raise MyError('name is required', 400)
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can update!', 403)
    subscription.name = new_name
    subscription.save()
    return subscription.data

@user_required
def get_sub_payments(req, sub_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can see payments!', 403)
    payments_data = []
    for p in PaymentModel.get_subscription_payments(sub_id):
        if p.status == 'Paid':
            payments_data.append(p.data)
    return payments_data

@user_required
def get_sub_app(req, sub_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if not subscription.appId:
        raise MyError('No app!', 404)
    if subscription.is_expired():
        raise MyError('Subscription expired!', 403)
    app = AppModel.get(subscription.appId)
    if not app:
        raise MyError('No such app: ' + subscription.appId, 404)
    data = app.data
    data['devBoxStatus'] = app.get_dev_box_status(req.user.token)
    return data

@user_required
def get_sub_app_repo_url(req, sub_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can see app!', 403)
    if not subscription.appId:
        raise MyError('No app!', 404)
    app = AppModel.get(subscription.appId)
    if not app:
        raise MyError('No such app: ' + subscription.appId, 404)
    repo_url = app.get_repo_download_url()
    return {'repoUrl': repo_url}

@user_required
def check_sub_app(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired() and (not req.user.isAdmin):
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    return {'ok': True}

@user_required
def update_sub_app_dev_box(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired() and (not req.user.isAdmin):
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    dev_box = app.devBox if app.devBox else {}
    body = req.body if isinstance(req.body, dict) else {}
    url = dev_box.get('url')
    status = dev_box.get('status')
    instanceId = dev_box.get('instanceId')
    if 'url' in body:   # null clears it
        url = None if body['url'] is None else _https_url(body['url'], 'url')
    if 'status' in body:   # null clears it; any text is a status the dev box server wants to show
        status = body['status']
        if status is not None:
            if not isinstance(status, str) or not status.strip() or len(status) > MAX_DEV_BOX_STATUS_LENGTH:
                raise MyError('Invalid dev box status', 400)
            status = status.strip()
    if 'instanceId' in body:   # null clears it
        instanceId = body['instanceId']
        if instanceId is not None:
            if not isinstance(instanceId, str) or not EC2_INSTANCE_ID.match(instanceId.strip()):
                raise MyError('Invalid instanceId: it must look like i-0123456789abcdef0', 400)
            instanceId = instanceId.strip()
    app.devBox = {'url': url, 'status': status, 'instanceId': instanceId}
    app.save()
    return {'ok': True}

@user_required
def update_sub_app(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired() and (not req.user.isAdmin):
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    body = req.body if isinstance(req.body, dict) else {}
    if 'status' in body:
        status = body['status']
        if not isinstance(status, str) or status not in APP_STATUSES:
            raise MyError('Invalid app status; it must be one of: ' + ', '.join(APP_STATUSES), 400)
        app.status = status
    if 'url' in body:
        app.url = _https_url(body['url'], 'app url')
    if 'initPassword' in body:   # the first admin's password, set by the dev box that created the app; null clears it
        password = body['initPassword']
        if password is not None and (not isinstance(password, str) or not password
                                     or len(password) > MAX_INIT_PASSWORD_LENGTH):
            raise MyError('Invalid initPassword: it must be a non-empty string of at most '
                          + str(MAX_INIT_PASSWORD_LENGTH) + ' characters', 400)
        app.initPassword = password
    app.save()
    return {'ok': True}

def _get_available_account_region():
    for account_region in ACCOUNT_REGIONS:
        apps = AppModel.query_all('accountRegionGSI', account_region)
        count = 0
        for app in apps:
            if app.status != 'Deleted':
                count = count + 1
        if count < MAX_APP_PER_REGION:
            return account_region.split(':')
    raise MyError('No available account and region', 400)

@user_required
def create_sub_app(req, sub_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can create app!', 403)
    if subscription.is_expired():
        raise MyError('Subscription has expired!', 403)
    if subscription.appId:
        raise MyError('One subscription can only have one app', 403)
    body = req.body if isinstance(req.body, dict) else {}
    name = body.get('appName')
    if not name:
        raise MyError('No name', 400)
    if not isinstance(name, str) or not APP_NAME.fullmatch(name) or len(name) > MAX_APP_NAME_LENGTH:
        raise MyError('The app name must look like sam-myapp: lowercase letters, digits and single hyphens, '
                      'at most ' + str(MAX_APP_NAME_LENGTH - len('sam-')) + ' characters after sam-', 400)
    apps = AppModel.query_all('nameGSI', name)
    for app in apps:
        if app.status != 'Deleted':
            raise MyError('Duplicated name: ' + name, 400)
    
    account, region = _get_available_account_region()
    s3_bucket = S3_BUCKET_PREFIX + account + '-' + region
    data = {
        'subscriptionId': sub_id,
        'accountRegion': account + ':' + region,
        'name': name,
        's3Bucket': s3_bucket,
        'status': 'Creating',
    }
    app = AppModel.create(data)
    subscription.appId = app.id
    subscription.save()
    input = {
        'name': name,
        'token': req.user.token,
        'repo': name,
        'prodApiServer': APP_DOMAIN,
        'action': 'initApp',
        'email': req.user.email,
        'subscriptionId': sub_id,
        'appId': app.id,
        's3Bucket': s3_bucket,
        'githubSource': GITHUB_SOURCE,
    }
    # Trigger the state machine. If it cannot be started, take the app back out so the subscription can try again.
    try:
        _start_dev_box_state_machine('initApp-' + app.id, input, account, region)
    except Exception as e:
        print('Cannot start the dev box state machine: ' + type(e).__name__)
        subscription.appId = None
        subscription.save()
        AppModel.delete(app.id)
        raise MyError('Cannot start creating the app; please try again', 502)
    return app.data

@user_required
def delete_sub_app(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired():
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)

    account, region = app.accountRegion.split(':')
    s3_bucket = S3_BUCKET_PREFIX + account + '-' + region
    input = {
        'name': app.name,
        'token': req.user.token,
        'repo': app.name,
        'prodApiServer': APP_DOMAIN,
        'action': 'deleteApp',
        'email': req.user.email,
        'subscriptionId': sub_id,
        'appId': app.id,
        's3Bucket': s3_bucket,
        'githubSource': GITHUB_SOURCE,
    }
    # Trigger the state machine. If it cannot be started, take the app back out so the subscription can try again.
    try:
        _start_dev_box_state_machine('deleteApp-' + app.id, input, account, region)
    except Exception as e:
        print('Cannot start the dev box state machine: ' + type(e).__name__)
        raise MyError('Cannot stop dev box; please try again', 502)
    return {'ok': True}

@user_required
def remove_sub_app_id(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired() and (not req.user.isAdmin):
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    if app.status != 'Deleted':
        raise MyError('App has not been deleted!', 403)
    subscription.appId = None
    subscription.save()
    return {'ok': True}


@user_required
def stop_sub_app_dev_box(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId and (not req.user.isAdmin):
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired() and (not req.user.isAdmin):
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    if not app.devBox:
        raise MyError('No app dev box: ' + app_id, 404)
    if not app.devBox['status'] == 'Ready':
        raise MyError('Dev box is not ready: ' + app_id, 404)

    app.devBox = {'status': 'Terminating'}
    app.save()

    account, region = app.accountRegion.split(':')
    s3_bucket = S3_BUCKET_PREFIX + account + '-' + region
    input = {
        'name': app.name,
        'token': req.user.token,
        'repo': app.name,
        'prodApiServer': APP_DOMAIN,
        'action': 'tearDownDevBox',
        'email': req.user.email,
        'subscriptionId': sub_id,
        'appId': app.id,
        's3Bucket': s3_bucket,
        'githubSource': GITHUB_SOURCE,
    }
    # Trigger the state machine. If it cannot be started, take the app back out so the subscription can try again.
    try:
        _start_dev_box_state_machine(_unique_execution_name('tearDownDevBox', app.id), input, account, region)
    except Exception as e:
        print('Cannot start the dev box state machine: ' + type(e).__name__)
        raise MyError('Cannot stop dev box; please try again', 502)
    return app.data

@user_required
def start_sub_app_dev_box(req, sub_id, app_id):
    subscription = _get_subscription(sub_id)
    if req.user.id != subscription.userId:
        raise MyError('Only owner can see app!', 403)
    if subscription.is_expired():
        raise MyError('Subscription has expired!', 403)
    if subscription.appId != app_id:
        raise MyError('Subscription does not have the app: ' + app_id, 403)
    app = AppModel.get(app_id)
    if not app:
        raise MyError('No such app: ' + app_id, 404)
    if not app.devBox:
        raise MyError('No app dev box: ' + app_id, 404)
    if not app.devBox['status'] == 'Terminated':
        raise MyError('Dev box is not terminated: ' + app_id, 404)

    app.devBox = {'status': 'Creating'}
    app.save()
    account, region = app.accountRegion.split(':')
    s3_bucket = S3_BUCKET_PREFIX + account + '-' + region
    input = {
        'name': app.name,
        'token': req.user.token,
        'repo': app.name,
        'prodApiServer': APP_DOMAIN,
        'action': 'launchDevBox',
        'email': req.user.email,
        'subscriptionId': sub_id,
        'appId': app.id,
        's3Bucket': s3_bucket,
        'githubSource': GITHUB_SOURCE,
    }
    # Trigger the state machine. If it cannot be started, take the app back out so the subscription can try again.
    try:
        _start_dev_box_state_machine(_unique_execution_name('launchDevBox', app.id), input, account, region)
    except Exception as e:
        print('Cannot start the dev box state machine: ' + type(e).__name__)
        raise MyError('Cannot stop dev box; please try again', 502)
    return app.data
