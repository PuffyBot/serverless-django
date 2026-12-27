import json
import os
import re
import secrets
import string

import boto3
import time
from urllib.parse import quote
import requests
from botocore.exceptions import ClientError, WaiterError

'''
Input: {name, amiId, token, repo, prodApiServer, action, email, subscriptionId, appId, s3Bucket, githubSource}
action: launchDevBox | tearDownDevBox | initApp | deleteApp
'''

LAUNCH_ACTIONS = ('launchDevBox', 'initApp', 'deleteApp')   # the actions that start a box
USER_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'user-data.sh')
DEFAULT_MODEL_ID = 'us.anthropic.claude-sonnet-4-6'
INIT_PASSWORD_LENGTH = 8
REQUEST_TIMEOUT = 10   # seconds, for each call to the box and to the studio API

# Everything below is written into a shell script, inside double quotes, so only plain characters are accepted.
AMI_ID_RE = re.compile(r'ami-[0-9a-f]{8,17}')
API_SERVER_RE = re.compile(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?')
ID_RE = re.compile(r'[A-Za-z0-9-]{1,64}')                                  # subscription and app ids
APP_NAME_RE = re.compile(r'sam-[a-z][a-z0-9]*(-[a-z0-9]+)*')               # what create-app.py makes
EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,200}\.[A-Za-z]{2,}')
GITHUB_RE = re.compile(r'https://[A-Za-z0-9.-]+/[A-Za-z0-9._~/-]+')
BUCKET_RE = re.compile(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]')
NAME_RE = re.compile(r'[A-Za-z0-9._-]{1,64}')
HOSTNAME_RE = re.compile(r'[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?')
INSTANCE_ID_RE = re.compile(r'i-([0-9a-f]{8}|[0-9a-f]{17})')
MODEL_ID_RE = re.compile(r'[A-Za-z0-9._:-]{1,128}')
UNSAFE_IN_SHELL = re.compile(r'["\\$`\n\r]')

EC2_TRUST_POLICY = json.dumps({
    'Version': '2012-10-17',
    'Statement': [{'Effect': 'Allow', 'Principal': {'Service': 'ec2.amazonaws.com'}, 'Action': 'sts:AssumeRole'}],
})
SSM_POLICY_ARN = 'arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore'   # a shell through Session Manager
MAX_INLINE_POLICY_CHARS = 10240  # IAM's limit for all inline policies of one role (whitespace not counted)
MAX_MANAGED_POLICY_CHARS = 6144  # IAM's limit for one managed policy, so for the permissions boundary
BOUNDARY_PREFIX = 'dev-box-boundary-'  # not `<name>-`, so the box's own IAM rights never reach its boundary
# The boundary of the roles of the app the box deploys (what create-app.py --boundary sets in template.yaml). The
# box's own boundary above is a different policy. The name does not start with `<name>-`, for the same reason.
APP_BOUNDARY_PREFIX = 'dev-box-lambda-boundary-'

# Used by both the box's policy and its boundary.
CFN_ACTIONS = ['cloudformation:CreateChangeSet', 'cloudformation:DescribeChangeSet',
               'cloudformation:ExecuteChangeSet', 'cloudformation:DeleteChangeSet',
               'cloudformation:DescribeStacks', 'cloudformation:DescribeStackEvents',
               'cloudformation:DescribeStackResources', 'cloudformation:ListStackResources',
               'cloudformation:GetTemplate', 'cloudformation:GetTemplateSummary',
               'cloudformation:DeleteStack']
ROLE_ACTIONS = ['iam:CreateRole', 'iam:DeleteRole', 'iam:GetRole', 'iam:UpdateRole',
                'iam:UpdateAssumeRolePolicy', 'iam:PutRolePolicy', 'iam:DeleteRolePolicy',
                'iam:GetRolePolicy', 'iam:ListRolePolicies', 'iam:AttachRolePolicy',
                'iam:DetachRolePolicy', 'iam:ListAttachedRolePolicies', 'iam:TagRole',
                'iam:UntagRole', 'iam:ListRoleTags']
POLICY_ACTIONS = ['iam:CreatePolicy', 'iam:DeletePolicy', 'iam:GetPolicy', 'iam:GetPolicyVersion',
                  'iam:ListPolicyVersions', 'iam:CreatePolicyVersion', 'iam:DeletePolicyVersion']
SAM_BUCKET_INFO_ACTIONS = ['s3:ListBucket', 's3:GetBucketLocation', 's3:GetBucketVersioning',
                           's3:GetEncryptionConfiguration']
SAM_UPLOAD_ACTIONS = ['s3:GetObject', 's3:PutObject', 's3:DeleteObject', 's3:AbortMultipartUpload',
                      's3:ListMultipartUploadParts']   # DeleteObject: `sam delete` removes the app's uploads
BEDROCK_ACTIONS = ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream']

_ec2_client = None
_iam_client = None
_sts_client = None


def _ec2():
    global _ec2_client
    if _ec2_client is None:
        _ec2_client = boto3.client('ec2')
    return _ec2_client


def _iam():
    global _iam_client
    if _iam_client is None:
        _iam_client = boto3.client('iam')
    return _iam_client


def _sts():
    global _sts_client
    if _sts_client is None:
        _sts_client = boto3.client('sts')
    return _sts_client


def _error_code(e):
    return e.response.get('Error', {}).get('Code')


def _check(value, pattern, message, max_length=None):
    if not isinstance(value, str) or not pattern.fullmatch(value) or (max_length and len(value) > max_length):
        raise ValueError(message)
    return value


def _validate(event):
    """The launch settings from the state machine input, checked. Raises ValueError for anything off."""
    event = event or {}
    action = event.get('action')
    if action not in LAUNCH_ACTIONS:   # tearDownDevBox launches nothing
        raise ValueError('action must be one of: ' + ', '.join(LAUNCH_ACTIONS))
    is_init_app = action == 'initApp'   # only initApp makes a box that builds a new app
    name = _check(event.get('name'), APP_NAME_RE, 'name (the app name) must look like sam-myapp', 63)
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')
    settings = {
        'ami_id': _check(event.get('amiId'), AMI_ID_RE, 'amiId must look like ami-0123456789abcdef0'),
        'name': name,
        'repo': _check(event.get('repo'), NAME_RE, 'repo must be 1-64 characters of letters, digits, ".", "_" or "-"'),
        'is_init_app': is_init_app,
        'values': {
            'PROD_API_SERVER': _check(event.get('prodApiServer'), API_SERVER_RE, 'prodApiServer must be an https:// URL'),
            'STUDIO_SUBSCRIPTION': _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid'),
            'STUDIO_APP': app_id,
            'STUDIO_APP_NAME': name,
            'APP_BOUNDARY': APP_BOUNDARY_PREFIX + app_id,   # a policy name; init-app passes it to create-app.py
            'S3_BUCKET': _check(event.get('s3Bucket'), BUCKET_RE, 's3Bucket is not a valid bucket name'),
            'MODEL_ID': _check(os.environ.get('MODEL_ID', DEFAULT_MODEL_ID), MODEL_ID_RE, 'MODEL_ID is not valid'),
            'STUDIO_EMAIL': '',
            'INIT_PASSWORD': '',
            'GITHUB_SOURCE': '',
        },
    }
    if is_init_app:   # only a box that creates the app needs these
        settings['values']['STUDIO_EMAIL'] = _check(event.get('email'), EMAIL_RE, 'email is not valid')
        settings['values']['GITHUB_SOURCE'] = _check(event.get('githubSource'), GITHUB_RE,
                                                     'githubSource must be an https:// URL')
    return settings


def _generate_password():
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(INIT_PASSWORD_LENGTH))


def _render_user_data(values):
    """user-data.sh with the @@NAME@@ values filled in."""
    with open(USER_DATA_PATH, encoding='utf-8') as f:
        script = f.read()
    for key, value in values.items():
        marker = f'@@{key}@@'
        if script.count(marker) != 1:
            raise RuntimeError(f'user-data.sh must contain {marker} exactly once')
        if UNSAFE_IN_SHELL.search(value):
            raise ValueError(f'{key} contains a character that is not allowed')
        script = script.replace(marker, value)
    leftover = re.search(r'@@[A-Z_]+@@', script)
    if leftover:
        raise RuntimeError(f'user-data.sh still has an unfilled value: {leftover.group(0)}')
    return script


def _default_network(ec2):
    """(vpc id, subnet id) of the default VPC. The subnet is the roomiest default subnet."""
    vpcs = ec2.describe_vpcs(Filters=[{'Name': 'isDefault', 'Values': ['true']}])['Vpcs']
    if not vpcs:
        raise RuntimeError('No default VPC in this region')
    vpc_id = vpcs[0]['VpcId']
    subnets = ec2.describe_subnets(Filters=[{'Name': 'vpc-id', 'Values': [vpc_id]},
                                            {'Name': 'default-for-az', 'Values': ['true']}])['Subnets']
    if not subnets:
        raise RuntimeError('The default VPC has no default subnet')
    return vpc_id, max(subnets, key=lambda s: s.get('AvailableIpAddressCount', 0))['SubnetId']


def _ensure_security_group(ec2, vpc_id, app_id, tags):
    """Security group: inbound 80 and 443 only (no SSH; use SSM Session Manager). Reuses the group on a retry."""
    group_name = f'dev-box-{app_id}'
    groups = ec2.describe_security_groups(Filters=[
        {'Name': 'group-name', 'Values': [group_name]},
        {'Name': 'vpc-id', 'Values': [vpc_id]},
    ])['SecurityGroups']
    if groups:
        group_id = groups[0]['GroupId']
    else:
        group_id = ec2.create_security_group(
            GroupName=group_name, Description='Dev box: HTTP and HTTPS', VpcId=vpc_id,
            TagSpecifications=[{'ResourceType': 'security-group', 'Tags': tags}])['GroupId']
    for port, label in ((80, 'HTTP (certificate issuance, redirect)'), (443, 'HTTPS')):
        try:
            ec2.authorize_security_group_ingress(GroupId=group_id, IpPermissions=[
                {'IpProtocol': 'tcp', 'FromPort': port, 'ToPort': port,
                 'IpRanges': [{'CidrIp': '0.0.0.0/0', 'Description': label}]}])
        except ClientError as e:
            if _error_code(e) != 'InvalidPermission.Duplicate':
                raise
    return group_id


def _role_statements(iam, name, app_boundary_arn):
    """The IAM statements for the app's roles, shared by the box's policy and its boundary.

    A role can be created, or given permissions, only if it carries the app's boundary (`app_boundary_arn`). So
    whatever the template says, the roles the box makes (the Lambda's) cannot do more than that boundary allows.
    Nothing here lets the box change or remove a role's boundary (no iam:PutRolePermissionsBoundary or
    iam:DeleteRolePermissionsBoundary), or touch the boundary policies themselves (their names do not start with
    `<name>-`). Taking permissions away, and deleting, need no boundary."""
    with_boundary = ['iam:CreateRole', 'iam:PutRolePolicy', 'iam:AttachRolePolicy']
    others = [a for a in ROLE_ACTIONS if a not in with_boundary]
    role = f'{iam}:role/{name}-*'
    return [
        {'Sid': 'AppRolesWithBoundary', 'Effect': 'Allow', 'Action': with_boundary, 'Resource': role,
         'Condition': {'StringEquals': {'iam:PermissionsBoundary': app_boundary_arn}}},
        {'Sid': 'AppRoles', 'Effect': 'Allow', 'Action': others, 'Resource': role},
    ]


def _app_bucket_arns(name):
    """The S3 buckets of the app called `name`, and their objects: any bucket named `name.*`, and the frontend
    bucket, `name-frontend-bucket-` and exactly 12 more characters (the stack id's last 12 hex digits). App names
    have no '.', and the exact length keeps `sam-a` from reaching the frontend bucket of `sam-a-b`."""
    buckets = [f'arn:aws:s3:::{name}.*', f'arn:aws:s3:::{name}-frontend-bucket-????????????']
    return buckets + [b + '/*' for b in buckets]


def _app_parameter_arns(region, account, name):
    """The app's SSM parameters, which hold its settings: /`name`/<NAME>. (In an ARN the name's leading '/' is
    dropped.) App names have no '/', so `/sam-a/*` cannot match `/sam-a-b/...`."""
    return f'arn:aws:ssm:{region}:{account}:parameter/{name}/*'


# What CloudFormation calls to create, update and delete an AWS::SSM::Parameter, and what the app reads with.
PARAMETER_DEPLOY_ACTIONS = ['ssm:PutParameter', 'ssm:DeleteParameter', 'ssm:GetParameter', 'ssm:GetParameters',
                            'ssm:AddTagsToResource', 'ssm:RemoveTagsFromResource', 'ssm:ListTagsForResource']
PARAMETER_READ_ACTIONS = ['ssm:GetParameter', 'ssm:GetParameters']


def _box_policy(account, region, name, repo, bucket, app_boundary_arn):
    """The permissions of the dev box: deploy and run the app called `name`, nothing else of the account's.

    Names follow how CloudFormation names things: the stack is `name`, and what it makes starts with `name-`
    (functions, roles, policies) or is chosen by the template (`name.users` tables, and the buckets in
    _app_bucket_arns). Using `name-` and not just `name` keeps `sam-a` from reaching `sam-ab`. An app called
    `sam-a-b` is still inside `sam-a`'s `sam-a-`, but not its tables or buckets: app names have no `.`, so
    `sam-a.*` cannot match `sam-a-b.users`."""
    cfn = f'arn:aws:cloudformation:{region}:{account}'
    iam = f'arn:aws:iam::{account}'
    sam_bucket = 'arn:aws:s3:::aws-sam-cli-managed-default-*'
    statements = [
        # -- deploy and delete the app's stack (sam build, sam deploy, delete-stack.py)
        {'Sid': 'AppStack', 'Effect': 'Allow',
         'Action': CFN_ACTIONS,
         'Resource': f'{cfn}:stack/{name}/*'},
        # `sam delete` looks for helper stacks of the app, even when it has none: the ECR companion stack
        # <stack>-<8 hex digits>-CompanionStack, before it deletes the app, and the Lambda Web Function code
        # bucket stack <stack>-<8 hex digits>-WebFunctionCode, after. The answer "does not exist" is fine; being
        # denied makes `sam delete` fail. So the box may read (only read) every stack named after the app, which
        # also covers a helper stack a later SAM CLI adds.
        {'Sid': 'SamHelperStackLookup', 'Effect': 'Allow', 'Action': 'cloudformation:DescribeStacks',
         'Resource': f'{cfn}:stack/{name}-*/*'},
        {'Sid': 'SamTransform', 'Effect': 'Allow', 'Action': 'cloudformation:CreateChangeSet',
         'Resource': f'arn:aws:cloudformation:{region}:aws:transform/Serverless-2016-10-31'},
        # -- SAM's shared upload bucket: read the bucket's details, and only touch this app's folder in it
        {'Sid': 'SamStack', 'Effect': 'Allow', 'Action': 'cloudformation:DescribeStacks',
         'Resource': f'{cfn}:stack/aws-sam-cli-managed-default/*'},
        {'Sid': 'SamBucketInfo', 'Effect': 'Allow',
         'Action': SAM_BUCKET_INFO_ACTIONS,
         'Resource': sam_bucket},   # ListBucket is needed for HeadObject on a missing file to answer 404, not 403
        {'Sid': 'SamUploads', 'Effect': 'Allow',
         'Action': SAM_UPLOAD_ACTIONS,
         'Resource': f'{sam_bucket}/{name}/*'},
        # -- what the stack creates
        {'Sid': 'AppBuckets', 'Effect': 'Allow', 'Action': 's3:*', 'Resource': _app_bucket_arns(name)},
        {'Sid': 'AppFunctions', 'Effect': 'Allow', 'Action': 'lambda:*',
         'Resource': f'arn:aws:lambda:{region}:{account}:function:{name}-*'},
        {'Sid': 'AppApi', 'Effect': 'Allow', 'Action': 'apigateway:*',
         'Resource': [f'arn:aws:apigateway:{region}::/restapis', f'arn:aws:apigateway:{region}::/restapis/*',
                      f'arn:aws:apigateway:{region}::/tags/*']},   # API ids are random: no way to name the app's own
        {'Sid': 'CloudFront', 'Effect': 'Allow', 'Action': 'cloudfront:*',   # creating, updating and invalidating
         'Resource': '*'},                                                   # distributions cannot be limited by name
        {'Sid': 'AppTables', 'Effect': 'Allow',
         'Action': ['dynamodb:CreateTable', 'dynamodb:DeleteTable', 'dynamodb:DescribeTable',
                    'dynamodb:UpdateTable', 'dynamodb:DescribeContinuousBackups',
                    'dynamodb:UpdateContinuousBackups', 'dynamodb:DescribeTimeToLive',
                    'dynamodb:UpdateTimeToLive', 'dynamodb:TagResource', 'dynamodb:UntagResource',
                    'dynamodb:ListTagsOfResource',
                    # and the data, because the box runs the app against these tables
                    'dynamodb:GetItem', 'dynamodb:PutItem', 'dynamodb:UpdateItem', 'dynamodb:DeleteItem',
                    'dynamodb:Query', 'dynamodb:Scan', 'dynamodb:BatchGetItem', 'dynamodb:BatchWriteItem'],
         'Resource': [f'arn:aws:dynamodb:{region}:{account}:table/{name}.*',
                      f'arn:aws:dynamodb:{region}:{account}:table/{name}.*/index/*']},
        # the app's settings: the stack creates them, and the box runs the app, which reads them
        {'Sid': 'AppParameters', 'Effect': 'Allow', 'Action': PARAMETER_DEPLOY_ACTIONS,
         'Resource': _app_parameter_arns(region, account, name)},
        *_role_statements(iam, name, app_boundary_arn),
        {'Sid': 'AppPolicies', 'Effect': 'Allow',
         'Action': POLICY_ACTIONS,
         'Resource': f'{iam}:policy/{name}-*'},
        {'Sid': 'PassRoleToLambda', 'Effect': 'Allow', 'Action': 'iam:PassRole',
         'Resource': f'{iam}:role/{name}-*',
         'Condition': {'StringEquals': {'iam:PassedToService': 'lambda.amazonaws.com'}}},
        # -- the app's code in the git bucket: only the folder of this repo
        {'Sid': 'RepoList', 'Effect': 'Allow', 'Action': 's3:ListBucket', 'Resource': f'arn:aws:s3:::{bucket}',
         'Condition': {'StringLike': {'s3:prefix': [repo, f'{repo}/*']}}},
        {'Sid': 'RepoObjects', 'Effect': 'Allow', 'Action': ['s3:GetObject', 's3:PutObject', 's3:DeleteObject'],
         'Resource': f'arn:aws:s3:::{bucket}/{repo}/*'},
        # -- the coding agent calls Claude through Bedrock
        {'Sid': 'CodingAgent', 'Effect': 'Allow',
         'Action': BEDROCK_ACTIONS,
         'Resource': [f'arn:aws:bedrock:*:{account}:inference-profile/*', 'arn:aws:bedrock:*::foundation-model/anthropic.*']},
    ]
    return {'Version': '2012-10-17', 'Statement': statements}


def _box_boundary(account, region, name, repo, bucket, app_boundary_arn):
    """The permissions boundary of the dev box's role: the most the box can ever do, whatever its own policy says.

    Only DynamoDB, S3, SSM parameters, Lambda, SES, CloudFront and Bedrock, each limited to the app's own names:
    tables, buckets, functions, roles and policies called `name-*`, and the `repo` folder of the git bucket.
    On top of that, the plumbing a deploy cannot do without (CloudFormation for the app's stack, API Gateway for
    its API, IAM PassRole to Lambda) and the Session Manager agent. The box's policy is checked against this in
    the tests, so the two cannot drift apart.

    This caps the box's own role. It does not cap the roles the box creates."""
    cfn = f'arn:aws:cloudformation:{region}:{account}'
    iam = f'arn:aws:iam::{account}'
    sam_bucket = 'arn:aws:s3:::aws-sam-cli-managed-default-*'
    statements = [
        {'Sid': 'Tables', 'Effect': 'Allow', 'Action': 'dynamodb:*',
         'Resource': [f'arn:aws:dynamodb:{region}:{account}:table/{name}.*',
                      f'arn:aws:dynamodb:{region}:{account}:table/{name}.*/index/*']},
        {'Sid': 'Buckets', 'Effect': 'Allow', 'Action': 's3:*', 'Resource': _app_bucket_arns(name)},
        {'Sid': 'Parameters', 'Effect': 'Allow', 'Action': PARAMETER_DEPLOY_ACTIONS,
         'Resource': _app_parameter_arns(region, account, name)},
        {'Sid': 'RepoList', 'Effect': 'Allow', 'Action': 's3:ListBucket', 'Resource': f'arn:aws:s3:::{bucket}',
         'Condition': {'StringLike': {'s3:prefix': [repo, f'{repo}/*']}}},
        {'Sid': 'RepoObjects', 'Effect': 'Allow', 'Action': ['s3:GetObject', 's3:PutObject', 's3:DeleteObject'],
         'Resource': f'arn:aws:s3:::{bucket}/{repo}/*'},
        {'Sid': 'Functions', 'Effect': 'Allow', 'Action': 'lambda:*',
         'Resource': f'arn:aws:lambda:{region}:{account}:function:{name}-*'},
        *_role_statements(iam, name, app_boundary_arn),
        {'Sid': 'Policies', 'Effect': 'Allow', 'Action': POLICY_ACTIONS, 'Resource': f'{iam}:policy/{name}-*'},
        {'Sid': 'PassRoleToLambda', 'Effect': 'Allow', 'Action': 'iam:PassRole', 'Resource': f'{iam}:role/{name}-*',
         'Condition': {'StringEquals': {'iam:PassedToService': 'lambda.amazonaws.com'}}},
        {'Sid': 'CloudFront', 'Effect': 'Allow', 'Action': 'cloudfront:*', 'Resource': '*'},
        {'Sid': 'Email', 'Effect': 'Allow', 'Action': ['ses:SendEmail', 'ses:SendRawEmail'], 'Resource': '*'},
        {'Sid': 'Bedrock', 'Effect': 'Allow', 'Action': BEDROCK_ACTIONS,
         'Resource': [f'arn:aws:bedrock:*:{account}:inference-profile/*', 'arn:aws:bedrock:*::foundation-model/anthropic.*']},
        # -- deploying: the stack, SAM's upload folder, and the API
        {'Sid': 'AppStack', 'Effect': 'Allow', 'Action': CFN_ACTIONS, 'Resource': f'{cfn}:stack/{name}/*'},
        {'Sid': 'SamHelperStackLookup', 'Effect': 'Allow', 'Action': 'cloudformation:DescribeStacks',
         'Resource': f'{cfn}:stack/{name}-*/*'},
        {'Sid': 'SamTransform', 'Effect': 'Allow', 'Action': 'cloudformation:CreateChangeSet',
         'Resource': f'arn:aws:cloudformation:{region}:aws:transform/Serverless-2016-10-31'},
        {'Sid': 'SamStack', 'Effect': 'Allow', 'Action': 'cloudformation:DescribeStacks',
         'Resource': f'{cfn}:stack/aws-sam-cli-managed-default/*'},
        {'Sid': 'SamBucketInfo', 'Effect': 'Allow', 'Action': SAM_BUCKET_INFO_ACTIONS, 'Resource': sam_bucket},
        {'Sid': 'SamUploads', 'Effect': 'Allow', 'Action': SAM_UPLOAD_ACTIONS, 'Resource': f'{sam_bucket}/{name}/*'},
        {'Sid': 'Api', 'Effect': 'Allow', 'Action': 'apigateway:*',
         'Resource': [f'arn:aws:apigateway:{region}::/restapis', f'arn:aws:apigateway:{region}::/restapis/*',
                      f'arn:aws:apigateway:{region}::/tags/*']},
        # -- what AmazonSSMManagedInstanceCore grants, minus ssm:GetParameter(s), which Session Manager does not need
        #    (the box may read only the app's own parameters: 'Parameters' above)
        {'Sid': 'SessionManager', 'Effect': 'Allow', 'Resource': '*',
         'Action': ['ssm:DescribeAssociation', 'ssm:GetDeployablePatchSnapshotForInstance', 'ssm:GetDocument',
                    'ssm:DescribeDocument', 'ssm:GetManifest', 'ssm:ListAssociations',
                    'ssm:ListInstanceAssociations', 'ssm:PutInventory', 'ssm:PutComplianceItems',
                    'ssm:PutConfigurePackageResult', 'ssm:UpdateAssociationStatus',
                    'ssm:UpdateInstanceAssociationStatus', 'ssm:UpdateInstanceInformation',
                    'ssmmessages:CreateControlChannel', 'ssmmessages:CreateDataChannel',
                    'ssmmessages:OpenControlChannel', 'ssmmessages:OpenDataChannel',
                    'ec2messages:AcknowledgeMessage', 'ec2messages:DeleteMessage', 'ec2messages:FailMessage',
                    'ec2messages:GetEndpoint', 'ec2messages:GetMessages', 'ec2messages:SendReply']},
    ]
    return {'Version': '2012-10-17', 'Statement': statements}


def _lambda_boundary(account, region, name):
    """The permissions boundary of the roles of the app the box deploys (the Lambda's): the most the app can
    ever do, whatever its template gives its roles. Only DynamoDB, S3, reading SSM parameters, SES, CloudFront and
    Bedrock, and its own logs. DynamoDB tables (`name.*`), S3 buckets (_app_bucket_arns), parameters (`/name/*`)
    and log groups (`name-*`) are limited to the app's names, so the app cannot reach another app's data. There is no IAM, STS, CloudFormation, EC2 or other Lambda here."""
    return {'Version': '2012-10-17', 'Statement': [
        {'Sid': 'Tables', 'Effect': 'Allow', 'Action': 'dynamodb:*',
         'Resource': [f'arn:aws:dynamodb:{region}:{account}:table/{name}.*',
                      f'arn:aws:dynamodb:{region}:{account}:table/{name}.*/index/*']},
        {'Sid': 'Buckets', 'Effect': 'Allow', 'Action': 's3:*', 'Resource': _app_bucket_arns(name)},
        {'Sid': 'Parameters', 'Effect': 'Allow', 'Action': PARAMETER_READ_ACTIONS,
         'Resource': _app_parameter_arns(region, account, name)},
        {'Sid': 'Email', 'Effect': 'Allow', 'Action': ['ses:SendEmail', 'ses:SendRawEmail'], 'Resource': '*'},
        {'Sid': 'Bedrock', 'Effect': 'Allow', 'Action': BEDROCK_ACTIONS,
         'Resource': [f'arn:aws:bedrock:*:{account}:inference-profile/*', 'arn:aws:bedrock:*::foundation-model/anthropic.*']},
        {'Sid': 'Invalidate', 'Effect': 'Allow',
         'Action': ['cloudfront:CreateInvalidation', 'cloudfront:GetInvalidation', 'cloudfront:ListInvalidations'],
         'Resource': '*'},
        {'Sid': 'Logs', 'Effect': 'Allow',
         'Action': ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'],
         'Resource': [f'arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{name}-*',
                      f'arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{name}-*:*']},
    ]}


def _ensure_boundary(account, app_id, policy, tags, prefix=BOUNDARY_PREFIX):
    """Create a permissions boundary as a managed policy named prefix+app_id (or update it, if an earlier launch
    left one). Returns its ARN."""
    size = len(json.dumps(policy, separators=(',', ':')))
    if size > MAX_MANAGED_POLICY_CHARS:
        raise RuntimeError(f'The dev box boundary is {size} characters; IAM allows {MAX_MANAGED_POLICY_CHARS}')
    iam = _iam()
    name = prefix + app_id
    document = json.dumps(policy)
    try:
        return iam.create_policy(PolicyName=name, PolicyDocument=document, Tags=tags,
                                 Description='Studio dev box: the most its role can do')['Policy']['Arn']
    except ClientError as e:
        if _error_code(e) != 'EntityAlreadyExists':
            raise
    arn = f'arn:aws:iam::{account}:policy/{name}'
    for version in iam.list_policy_versions(PolicyArn=arn)['Versions']:   # IAM keeps at most 5 versions
        if not version['IsDefaultVersion']:
            iam.delete_policy_version(PolicyArn=arn, VersionId=version['VersionId'])
    iam.create_policy_version(PolicyArn=arn, PolicyDocument=document, SetAsDefault=True)
    return arn


def _ensure_instance_profile(role_name, policy, boundary_arn, tags):
    """Create (or update, if it is left over from an earlier launch) the box's role with this policy, and an
    instance profile of the same name holding it. Returns the role's ARN."""
    size = len(json.dumps(policy, separators=(',', ':')))
    if size > MAX_INLINE_POLICY_CHARS:
        raise RuntimeError(f'The dev box policy is {size} characters; IAM allows {MAX_INLINE_POLICY_CHARS}')
    iam = _iam()
    for attempt in range(6):   # a policy made a moment ago may not be visible yet
        try:
            role_arn = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=EC2_TRUST_POLICY, Tags=tags,
                                       PermissionsBoundary=boundary_arn,
                                       Description='Studio dev box: deploys and runs one app')['Role']['Arn']
            break
        except ClientError as e:
            code = _error_code(e)
            if code == 'EntityAlreadyExists':
                role_arn = iam.get_role(RoleName=role_name)['Role']['Arn']
                iam.put_role_permissions_boundary(RoleName=role_name, PermissionsBoundary=boundary_arn)
                break
            if code != 'NoSuchEntity' or attempt == 5:
                raise
            time.sleep(2)
    iam.put_role_policy(RoleName=role_name, PolicyName='DevBoxPolicy', PolicyDocument=json.dumps(policy))
    iam.attach_role_policy(RoleName=role_name, PolicyArn=SSM_POLICY_ARN)
    try:
        iam.create_instance_profile(InstanceProfileName=role_name, Tags=tags)
    except ClientError as e:
        if _error_code(e) != 'EntityAlreadyExists':
            raise
    profile = iam.get_instance_profile(InstanceProfileName=role_name)['InstanceProfile']
    if not any(r['RoleName'] == role_name for r in profile.get('Roles', [])):
        iam.add_role_to_instance_profile(InstanceProfileName=role_name, RoleName=role_name)
    return role_arn


def _run_instances_when_profile_ready(ec2, **kwargs):
    """A new IAM role or profile takes a few seconds to become usable by EC2, so retry while it says it is not."""
    for attempt in range(18):
        try:
            return ec2.run_instances(**kwargs)
        except ClientError as e:
            message = e.response.get('Error', {}).get('Message', '').lower()
            about_profile = 'instance profile' in message or 'iaminstanceprofile' in message
            if _error_code(e) != 'InvalidParameterValue' or not about_profile or attempt == 17:
                raise
            time.sleep(5)


def _root_volume(ec2, ami_id, size_gb):
    """Root EBS mapping for the AMI's own root device, resized to size_gb. Also checks the AMI is arm64."""
    images = ec2.describe_images(ImageIds=[ami_id])['Images']
    if not images:
        raise RuntimeError(f'AMI {ami_id} not found')
    image = images[0]
    if image.get('Architecture') != 'arm64':
        raise RuntimeError(f'AMI {ami_id} is {image.get("Architecture")}, but t4g instances need arm64')
    root = image['RootDeviceName']
    for mapping in image.get('BlockDeviceMappings', []):
        current = mapping.get('Ebs', {}).get('VolumeSize')
        if mapping['DeviceName'] == root and current and current > size_gb:
            raise RuntimeError(f'AMI root volume is {current} GB, larger than the requested {size_gb} GB')
    return [{'DeviceName': root,
             'Ebs': {'VolumeSize': size_gb, 'VolumeType': 'gp3', 'DeleteOnTermination': True}}]


def _find_running_box(ec2, app_id):
    """The pending or running dev box instance of this app, or None. (A launch never reuses it: see the caller.)"""
    reservations = ec2.describe_instances(Filters=[
        {'Name': 'tag:DevBoxApp', 'Values': [app_id]},
        {'Name': 'instance-state-name', 'Values': ['pending', 'running']},
    ])['Reservations']
    instances = [i for r in reservations for i in r['Instances']]
    return instances[0] if instances else None


def _public_ip_when_running(ec2, instance_id):
    """Wait for the instance to run, then return its public IPv4 address."""
    try:
        ec2.get_waiter('instance_running').wait(InstanceIds=[instance_id], WaiterConfig={'Delay': 3, 'MaxAttempts': 40})
    except WaiterError:
        raise RuntimeError(f'{instance_id} did not reach the running state in time') from None
    reservations = ec2.describe_instances(InstanceIds=[instance_id])['Reservations']
    ip = reservations[0]['Instances'][0].get('PublicIpAddress')
    if not ip:
        raise RuntimeError(f'{instance_id} has no public IPv4 address')
    return ip


def handle_ec2_creation(event, context):
    """Launch the studio dev box instance from the AMI.

    Input:  {name, amiId, action, repo, prodApiServer, email, subscriptionId, appId, s3Bucket, githubSource}
            action is launchDevBox, initApp or deleteApp. name is the app's name (sam-...), repo the folder of its
            git repo in the s3Bucket. email and githubSource are only needed for initApp; there is no token here.
    Output: {instanceId, securityGroupId, publicIp, hostname, url, initPassword, roleArn, instanceProfileName,
            boundaryPolicyArn, appBoundaryPolicyArn}
            boundaryPolicyArn is the box's own ceiling; appBoundaryPolicyArn is the ceiling its app's roles must carry.
            initPassword is the admin password generated for this box (8 letters and digits); it is None unless
            action is initApp.

    action initApp means this box is made to create and deploy a new app, so it gets the settings init-app needs
    (the email, the generated password and the GitHub source).

    There is no Elastic IP: the instance gets an ordinary public address. Its user-data script reads that address
    from the instance metadata, then writes dev-box.env and the Caddyfile for https://<ip with dashes>.sslip.io, sets
    the git identity, and starts Caddy. The address changes if the instance is ever stopped and started.

    A launch always makes a new box. If a pending or running box tagged with the same appId exists, it raises
    instead of launching a second one.
    """
    settings = _validate(event)
    app_id = settings['values']['STUDIO_APP']
    instance_type = os.environ['INSTANCE_TYPE']
    volume_gb = int(os.environ['VOLUME_SIZE_GB'])
    ec2 = _ec2()

    # Every launch makes a new box and never reuses one. If this app already has a box, stop instead of
    # paying for a second one; terminate the old one first.
    existing = _find_running_box(ec2, app_id)
    if existing:
        raise RuntimeError(f"This app already has a dev box ({existing['InstanceId']}); terminate it before launching another")

    tags = [{'Key': 'Name', 'Value': f"dev-box-{settings['name']}"}, {'Key': 'DevBoxApp', 'Value': app_id}]
    values = settings['values']
    values = dict(values)
    password = None
    if settings['is_init_app']:
        password = values['INIT_PASSWORD'] = _generate_password()
    user_data = _render_user_data(values)

    # The role first: it is made from the input, so it can only ever reach this app. Then the instance uses it.
    region = os.environ.get('AWS_REGION') or os.environ.get('AWS_DEFAULT_REGION') or ec2.meta.region_name
    account = _sts().get_caller_identity()['Account']
    name, repo, bucket = settings['name'], settings['repo'], values['S3_BUCKET']
    # Two boundaries. The app's (APP_BOUNDARY in the box's settings) is what init-app puts on the roles of the
    # template; the box's policy only lets it create roles that carry it. The box's own caps the box's role.
    app_boundary_arn = _ensure_boundary(account, app_id, _lambda_boundary(account, region, name), tags,
                                        APP_BOUNDARY_PREFIX)
    expected = f'arn:aws:iam::{account}:policy/{values["APP_BOUNDARY"]}'
    if app_boundary_arn != expected:
        raise RuntimeError(f'The app boundary is {app_boundary_arn}, not {expected}')
    policy = _box_policy(account, region, name, repo, bucket, app_boundary_arn)
    role_name = f'dev-box-{app_id}'
    boundary = _box_boundary(account, region, name, repo, bucket, app_boundary_arn)
    boundary_arn = _ensure_boundary(account, app_id, boundary, tags)
    role_arn = _ensure_instance_profile(role_name, policy, boundary_arn, tags)

    vpc_id, subnet_id = _default_network(ec2)
    security_group_id = _ensure_security_group(ec2, vpc_id, app_id, tags)
    resp = _run_instances_when_profile_ready(
        ec2,
        ImageId=settings['ami_id'],
        InstanceType=instance_type,
        MinCount=1, MaxCount=1,
        # The public address is asked for explicitly, so it does not depend on the subnet's own setting.
        NetworkInterfaces=[{'DeviceIndex': 0, 'SubnetId': subnet_id, 'AssociatePublicIpAddress': True,
                            'Groups': [security_group_id]}],
        IamInstanceProfile={'Name': role_name},
        BlockDeviceMappings=_root_volume(ec2, settings['ami_id'], volume_gb),
        UserData=user_data,  # boto3 base64-encodes this
        # IMDSv2 only. Hop limit 1 keeps containers on the box from reaching the instance credentials.
        MetadataOptions={'HttpTokens': 'required', 'HttpEndpoint': 'enabled', 'HttpPutResponseHopLimit': 1},
        TagSpecifications=[{'ResourceType': rt, 'Tags': tags} for rt in ('instance', 'volume')],
    )
    instance_id = resp['Instances'][0]['InstanceId']
    ip = _public_ip_when_running(ec2, instance_id)
    return _result(instance_id, security_group_id, ip, password, role_arn, role_name, boundary_arn, app_boundary_arn)


def _result(instance_id, security_group_id, ip, password, role_arn, instance_profile, boundary_arn,
            app_boundary_arn):
    hostname = ip.replace('.', '-') + '.sslip.io'
    return {'instanceId': instance_id, 'securityGroupId': security_group_id, 'publicIp': ip,
            'hostname': hostname, 'url': f'https://{hostname}', 'initPassword': password,
            'roleArn': role_arn, 'instanceProfileName': instance_profile, 'boundaryPolicyArn': boundary_arn,
            'appBoundaryPolicyArn': app_boundary_arn}


def handle_check_ec2(event, context):
    """Check whether the new dev box is serving, and if so report it to the studio API.

    Input:  {hostname, token, repo, prodApiServer, subscriptionId, appId, instanceId}
            token is the user's, as for the box's own checks: the box accepts it only for the owner of this
            subscription and app. It is sent only to this box and to the studio API, and is never logged.
    Output: True once the box answered 200 and the studio API was updated (status 'Setting up', the box's url
            and its instanceId), otherwise False. The state machine calls this repeatedly until it returns True.
            Input that is wrong raises ValueError instead, since waiting will not fix it.
    """
    event = event or {}
    hostname = event.get('hostname')
    token = event.get('token')
    repo = event.get('repo')
    prod_api_server = event.get('prodApiServer')
    instance_id = event.get('instanceId')
    if not isinstance(hostname, str) or not HOSTNAME_RE.fullmatch(hostname):
        raise ValueError('hostname must be a plain host name')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    repo = _check(repo, NAME_RE, 'repo must be 1-64 characters of letters, digits, ".", "_" or "-"')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')
    if not isinstance(instance_id, str) or not INSTANCE_ID_RE.fullmatch(instance_id):
        raise ValueError('instanceId must look like i-0123456789abcdef0')

    url = f'https://{hostname}'
    # The box is expected to be unreachable while it boots, gets its certificate and starts the dev-box server,
    # so connection, TLS and timeout errors just mean "not ready yet". TLS verification stays on: a certificate
    # that is not valid yet is "not ready" too.
    try:
        resp = requests.post(f'{url}/dev-box/status', json={'token': token, 'repo': repo}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException:
        return False
    if resp.status_code != 200:
        return False

    update = (f"{prod_api_server.rstrip('/')}/Prod/api/subscription/update-sub-app-dev-box/"
              f"{quote(subscription_id, safe='')}/{quote(app_id, safe='')}")
    try:
        resp = requests.post(update, json={'url': url, 'status': 'Setting up', 'instanceId': instance_id},
                             headers={'Authorization': token}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException:
        return False
    return resp.status_code == 200


SERVICE_KEYS = ('frontendService', 'backendService', 'codingAgentService')
STATUS_POLL_SECONDS = 10
SETUP_REQUEST_MAX_SECONDS = 600  # the box's setup call may clone the repo, which can take minutes
SAFETY_MARGIN_SECONDS = 30       # stop waiting this long before the Lambda timeout, so we can fail cleanly


def handle_dev_box_setup(event, context):
    """Set up a dev box for an app that already exists (any action but initApp): clone its code, start the services,
    wait for them, then mark the box Ready in the studio.

    Input:  {hostname, token, repo, prodApiServer, subscriptionId, appId, s3Bucket}
            s3Bucket is the git bucket the app's code is in, under the folder `repo`.
    Output: {status: 'Ready', url: 'https://<hostname>'}
    Raises if setup fails, a service fails or is missing, the wait runs out of time, or the final update is
    rejected, so the state machine can retry or catch. It is safe to run again: the box's setup endpoint skips an
    existing clone and only restarts services whose directory changed.
    """
    event = event or {}
    hostname = event.get('hostname')
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(hostname, str) or not HOSTNAME_RE.fullmatch(hostname):
        raise ValueError('hostname must be a plain host name')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    repo = _check(event.get('repo'), NAME_RE, 'repo must be 1-64 characters of letters, digits, ".", "_" or "-"')
    git_bucket = _check(event.get('s3Bucket'), BUCKET_RE, 's3Bucket is not a valid bucket name')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')

    def seconds_left():
        return context.get_remaining_time_in_millis() / 1000 - SAFETY_MARGIN_SECONDS

    url = f'https://{hostname}'

    # 1. Ask the box to set itself up.
    try:
        resp = requests.post(f'{url}/dev-box/setup',
                             json={'token': token, 'repo': repo, 'gitBucket': git_bucket},
                             timeout=(REQUEST_TIMEOUT, max(REQUEST_TIMEOUT, min(SETUP_REQUEST_MAX_SECONDS, seconds_left()))))
    except requests.RequestException as e:
        raise RuntimeError(f'dev-box/setup request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'dev-box/setup returned {resp.status_code}: {resp.text[:1000]}')

    # 2. Wait until all three services are active.
    last = {}
    while True:
        try:
            resp = requests.post(f'{url}/dev-box/status', json={'token': token, 'repo': repo},
                                 timeout=REQUEST_TIMEOUT)
            if resp.status_code == 200:
                last = resp.json()
        except (requests.RequestException, ValueError):
            pass  # transient; keep polling
        states = {k: last.get(k) for k in SERVICE_KEYS}
        if all(v == 'active' for v in states.values()):
            break
        # These do not fix themselves (the units have no Restart=), so fail fast instead of waiting.
        broken = {k: v for k, v in states.items() if v in ('failed', 'not-installed')}
        if broken:
            raise RuntimeError(f'Dev box services cannot start: {broken}')
        if seconds_left() < STATUS_POLL_SECONDS + REQUEST_TIMEOUT:
            raise RuntimeError(f'Timed out waiting for services to become active: {states}')
        time.sleep(STATUS_POLL_SECONDS)

    # 3. Tell the studio the box is ready. Its url and instanceId were stored by handle_check_ec2 and stay.
    update = (f"{prod_api_server.rstrip('/')}/Prod/api/subscription/update-sub-app-dev-box/"
              f"{quote(subscription_id, safe='')}/{quote(app_id, safe='')}")
    try:
        resp = requests.post(update, json={'status': 'Ready'}, headers={'Authorization': token},
                             timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-sub-app-dev-box request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-sub-app-dev-box returned {resp.status_code}')
    return {'status': 'Ready', 'url': url}


def handle_init_app(event, context):
    """Start creating the app on a new dev box (action initApp). First marks the app Initializing in the studio,
    then asks the box to build and deploy the app itself.

    Input:  {hostname, token, prodApiServer, subscriptionId, appId}
    Output: {status: 'Initializing', url: 'https://<hostname>'}

    The box answers 202 at once and carries on in the background: it clones the template, deploys the app and
    reports its own progress and the final Ready or Failed to the studio. So this function does not wait for the
    app. It raises if the studio or the box refuses, so the state machine can retry or catch.
    A box that is already initializing answers 409, which counts as started, so running this again is safe.
    """
    event = event or {}
    hostname = event.get('hostname')
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(hostname, str) or not HOSTNAME_RE.fullmatch(hostname):
        raise ValueError('hostname must be a plain host name')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')

    url = f'https://{hostname}'

    # 1. The app is now Initializing.
    update = (f"{prod_api_server.rstrip('/')}/Prod/api/subscription/update-sub-app/"
              f"{quote(subscription_id, safe='')}/{quote(app_id, safe='')}")
    try:
        resp = requests.post(update, json={'status': 'Initializing'}, headers={'Authorization': token},
                             timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-sub-app request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-sub-app returned {resp.status_code}')

    # 2. The box builds the app. The token goes only to this box, which checks it with the studio.
    try:
        resp = requests.post(f'{url}/dev-box/init-app', json={'token': token}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'dev-box/init-app request failed: {type(e).__name__}') from None
    if resp.status_code not in (202, 409):
        raise RuntimeError(f'dev-box/init-app returned {resp.status_code}: {resp.text[:1000]}')
    return {'status': 'Initializing', 'url': url}



GET_APP_TIMEOUT = 45   # get-sub-app also asks the dev box for its status, which can take up to 30 seconds
APP_STATUS_NAMES = ('Creating', 'Initializing', 'Ready', 'Failed', 'Deleting', 'Deleted')   # as in the studio's AppModel
FINAL_APP_STATUSES = ('Ready', 'Failed')   # when a new app is made; a deletion waits for Deleted or Failed


def handle_check_app(event, context):
    """Check whether the app has finished being created: its status in the studio is Ready or Failed.

    Input:  {token, prodApiServer, subscriptionId, doneStatuses (optional)}
            doneStatuses lists the statuses that end the wait; the default is ['Ready', 'Failed'] (an app being
            created). Use ['Deleted', 'Failed'] to wait for an app being deleted.
    Output: {done, status, url}
            done is True when the status is one of doneStatuses, else False; the state machine waits and calls
            this again until done, then decides what Failed means. It does not raise for Failed.
    A studio that cannot be reached, or answers with a server error, counts as not done yet. An answer that
    waiting will not fix (not the owner, no such subscription or app, a reply that is not an app) raises.
    """
    event = event or {}
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    done_statuses = event.get('doneStatuses', FINAL_APP_STATUSES)
    if (not isinstance(done_statuses, (list, tuple)) or not done_statuses
            or any(x not in APP_STATUS_NAMES for x in done_statuses)):
        raise ValueError('doneStatuses must be a list of app statuses: ' + ', '.join(APP_STATUS_NAMES))

    get_app = (f"{prod_api_server.rstrip('/')}/Prod/api/subscription/get-sub-app/"
               f"{quote(subscription_id, safe='')}")
    try:
        resp = requests.get(get_app, headers={'Authorization': token}, timeout=GET_APP_TIMEOUT)
    except requests.RequestException:
        return {'done': False, 'status': None, 'url': None}
    if resp.status_code >= 500:
        return {'done': False, 'status': None, 'url': None}
    if resp.status_code != 200:
        raise RuntimeError(f'get-sub-app returned {resp.status_code}')
    try:
        data = resp.json()
        status = data.get('status')
        url = data.get('url')
    except (ValueError, AttributeError):
        raise RuntimeError('get-sub-app did not return an app') from None
    return {'done': status in done_statuses, 'status': status, 'url': url}


def _tag(tags, key):
    return next((t.get('Value') for t in tags or [] if t.get('Key') == key), None)


def _delete_boundary_policy(arn):
    """Delete a managed policy and its old versions. Returns True when it is gone (or was never there), and False
    when IAM refuses because roles still use it as their boundary or policy."""
    iam = _iam()
    try:
        for version in iam.list_policy_versions(PolicyArn=arn)['Versions']:
            if not version['IsDefaultVersion']:
                iam.delete_policy_version(PolicyArn=arn, VersionId=version['VersionId'])
        iam.delete_policy(PolicyArn=arn)
    except ClientError as e:
        code = _error_code(e)
        if code == 'NoSuchEntity':
            return True
        if code == 'DeleteConflict':
            return False
        raise
    return True


def _delete_box_role(role_name, app_id):
    """Delete the box's instance profile and role. Returns True if it deleted the role, False if it was gone."""
    iam = _iam()
    try:
        role = iam.get_role(RoleName=role_name)['Role']
    except ClientError as e:
        if _error_code(e) == 'NoSuchEntity':
            role = None
        else:
            raise
    if role is not None and _tag(role.get('Tags'), 'DevBoxApp') != app_id:
        raise RuntimeError(f'{role_name} is not the dev box role of app {app_id}; refusing to delete it')
    try:   # the profile first: a role cannot be deleted while it is in a profile
        profile = iam.get_instance_profile(InstanceProfileName=role_name)['InstanceProfile']
        for member in profile.get('Roles', []):
            iam.remove_role_from_instance_profile(InstanceProfileName=role_name, RoleName=member['RoleName'])
        iam.delete_instance_profile(InstanceProfileName=role_name)
    except ClientError as e:
        if _error_code(e) != 'NoSuchEntity':
            raise
    if role is None:
        return False
    for name in iam.list_role_policies(RoleName=role_name)['PolicyNames']:
        iam.delete_role_policy(RoleName=role_name, PolicyName=name)
    for policy in iam.list_attached_role_policies(RoleName=role_name)['AttachedPolicies']:
        iam.detach_role_policy(RoleName=role_name, PolicyArn=policy['PolicyArn'])
    iam.delete_role(RoleName=role_name)
    return True


def handle_dev_box_tear_down(event, context):
    """Tear down the dev box of an app: mark it Tearing down, terminate the instance, then delete its security
    group, its IAM role and instance profile, and the box's and the app's permissions boundaries.

    Input:  {token, prodApiServer, subscriptionId, appId}
    Output: {instanceIds, securityGroupDeleted, roleDeleted, boundaryDeleted, appBoundaryDeleted}
            The app's boundary belongs to the app, not to the box: it is deleted only when the app's status in the
            studio is Deleted. For any other status it is left alone and appBoundaryDeleted is false. Even when
            the app is Deleted, IAM keeps the policy while roles still carry it (also false).

    The box is found through the studio (get-sub-app has its instance id), and also by the DevBoxApp tag, so a
    box the studio lost track of is removed too. Only what is tagged for this app is touched. Safe to run
    again after a partial failure: what is already gone is skipped. At the end the studio's dev box is set to
    {status: 'Terminated', url: null, instanceId: null}. Until then it stays `Tearing down`, so a failed run can
    be repeated: the instance id is still there to find the box.

    The very last step, only when the app's status is Deleted: take the app off the subscription
    (remove-sub-app-id), so the subscription can make a new one. It has to come last, because after it the
    studio no longer answers get-sub-app or update-sub-app-dev-box for this subscription. A failure there raises,
    after everything else is done; running this again then fails on get-sub-app, so retry the call by hand.
    """
    event = event or {}
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')
    base = prod_api_server.rstrip('/')

    # 1. The dev box's details from the studio. Nothing is changed if this fails.
    try:
        resp = requests.get(f"{base}/Prod/api/subscription/get-sub-app/{quote(subscription_id, safe='')}",
                            headers={'Authorization': token}, timeout=GET_APP_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'get-sub-app request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'get-sub-app returned {resp.status_code}')
    try:
        data = resp.json()
        dev_box = data.get('devBox') or {}
        studio_app_id = data.get('id')
        app_status = data.get('status')
    except (ValueError, AttributeError):
        raise RuntimeError('get-sub-app did not return an app') from None
    if studio_app_id is not None and studio_app_id != app_id:
        raise RuntimeError('The subscription belongs to a different app than appId')
    known_id = dev_box.get('instanceId') if isinstance(dev_box, dict) else None
    if known_id is not None and not (isinstance(known_id, str) and INSTANCE_ID_RE.fullmatch(known_id)):
        raise RuntimeError('The studio has an instance id that is not valid')

    # 2. Tell the studio. If it refuses (the token is not the owner's), stop before anything is destroyed.
    update = (f"{base}/Prod/api/subscription/update-sub-app-dev-box/"
              f"{quote(subscription_id, safe='')}/{quote(app_id, safe='')}")
    try:
        resp = requests.post(update, json={'status': 'Tearing down'}, headers={'Authorization': token},
                             timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-sub-app-dev-box request failed: {type(e).__name__}; nothing was terminated') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-sub-app-dev-box returned {resp.status_code}; nothing was terminated')

    ec2 = _ec2()
    account = _sts().get_caller_identity()['Account']
    name = f'dev-box-{app_id}'

    # 3. The instances of this app: the one the studio knows, and any other with the app's tag. Anything the
    # studio names that is not tagged for this app is refused, not terminated.
    instances = {}
    if known_id:
        try:
            for r in ec2.describe_instances(InstanceIds=[known_id])['Reservations']:
                for i in r['Instances']:
                    if _tag(i.get('Tags'), 'DevBoxApp') != app_id:
                        raise RuntimeError(f'{known_id} is not a dev box of app {app_id}; refusing to terminate it')
                    instances[i['InstanceId']] = i
        except ClientError as e:
            if _error_code(e) not in ('InvalidInstanceID.NotFound', 'InvalidInstanceID.Malformed'):
                raise
    for r in ec2.describe_instances(Filters=[{'Name': 'tag:DevBoxApp', 'Values': [app_id]}])['Reservations']:
        for i in r['Instances']:
            instances[i['InstanceId']] = i
    live = [iid for iid, i in instances.items() if i['State']['Name'] != 'terminated']

    # 4. Terminate them and wait: the security group and the role are in use until the instances are gone.
    if live:
        ec2.terminate_instances(InstanceIds=live)
        ec2.get_waiter('instance_terminated').wait(InstanceIds=live, WaiterConfig={'Delay': 5, 'MaxAttempts': 90})

    # 5. The security group of the box. Its network interface can take a moment to let go.
    group_ids = {g['GroupId'] for i in instances.values() for g in i.get('SecurityGroups', [])
                 if g.get('GroupName') == name}
    for g in ec2.describe_security_groups(Filters=[{'Name': 'group-name', 'Values': [name]},
                                                   {'Name': 'tag:DevBoxApp', 'Values': [app_id]}])['SecurityGroups']:
        group_ids.add(g['GroupId'])
    group_deleted = False
    for group_id in sorted(group_ids):
        for attempt in range(36):
            try:
                ec2.delete_security_group(GroupId=group_id)
                group_deleted = True
                break
            except ClientError as e:
                code = _error_code(e)
                if code == 'InvalidGroup.NotFound':
                    break
                if code != 'DependencyViolation' or attempt == 35:
                    raise
                time.sleep(5)

    # 6. The IAM side: the role first, since it uses the box's boundary. The app's boundary stays if the app's
    # own roles still carry it.
    role_deleted = _delete_box_role(name, app_id)
    boundary_deleted = _delete_boundary_policy(f'arn:aws:iam::{account}:policy/{BOUNDARY_PREFIX}{app_id}')
    app_boundary_deleted = False
    if app_status == 'Deleted':   # only a deleted app gives up its boundary
        app_boundary_deleted = _delete_boundary_policy(f'arn:aws:iam::{account}:policy/{APP_BOUNDARY_PREFIX}{app_id}')

    # 7. Everything is gone: clear the box's details in the studio.
    try:
        resp = requests.post(update, json={'status': 'Terminated', 'url': None, 'instanceId': None},
                             headers={'Authorization': token}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'The dev box is torn down, but update-sub-app-dev-box request failed: '
                           f'{type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'The dev box is torn down, but update-sub-app-dev-box returned {resp.status_code}')

    # 8. The deleted app leaves the subscription. The studio only allows this for an app whose status is Deleted.
    if app_status == 'Deleted':
        remove = (f"{base}/Prod/api/subscription/remove-sub-app-id/"
                  f"{quote(subscription_id, safe='')}/{quote(app_id, safe='')}")
        try:
            resp = requests.post(remove, json={}, headers={'Authorization': token}, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as e:
            raise RuntimeError(f'The dev box is torn down, but remove-sub-app-id request failed: '
                               f'{type(e).__name__}') from None
        if resp.status_code != 200:
            raise RuntimeError(f'The dev box is torn down, but remove-sub-app-id returned {resp.status_code}')

    return {'instanceIds': sorted(live), 'securityGroupDeleted': group_deleted, 'roleDeleted': role_deleted,
            'boundaryDeleted': boundary_deleted, 'appBoundaryDeleted': app_boundary_deleted}


DEV_BOX_URL_RE = re.compile(r'https://(\d{1,3}(?:-\d{1,3}){3}\.sslip\.io)/?')   # what handle_ec2_creation makes


def handle_delete_app(event, context):
    """First step of deleting an app: mark it Deleting, and if it has a dev box, tell the box to delete it.

    Input:  {token, prodApiServer, subscriptionId, appId, repo, s3Bucket}
            repo is the app's name (its folder on the box and in the git bucket), s3Bucket the git bucket.
    Output: {hasDevBox, hostname}
            hasDevBox false: the app has no dev box and nothing else was done. The state machine launches one
            (handle_ec2_creation, then handle_check_ec2 until it is up) and calls this function again.
            hasDevBox true:  the box's /dev-box/delete-app was started (it answers 202 and works in the
            background; it sets the app to Deleted, or Failed, when it finishes). The state machine then calls
            handle_check_app with doneStatuses ['Deleted', 'Failed'] until done, and then tears the box down.

    The box address comes from the studio's record, so it must have the exact form this launcher gives its boxes
    (https://<ip with dashes>.sslip.io): the user's token is sent there. A 409 from the box (it is busy with
    another job) raises, since the delete did not start.
    """
    event = event or {}
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    subscription_id = _check(event.get('subscriptionId'), ID_RE, 'subscriptionId is not valid')
    app_id = _check(event.get('appId'), ID_RE, 'appId is not valid')
    repo = _check(event.get('repo'), NAME_RE, 'repo must be 1-64 characters of letters, digits, ".", "_" or "-"')
    git_bucket = _check(event.get('s3Bucket'), BUCKET_RE, 's3Bucket is not a valid bucket name')
    base = prod_api_server.rstrip('/')

    # 1. The app is now Deleting.
    update = f"{base}/Prod/api/subscription/update-sub-app/{quote(subscription_id, safe='')}/{quote(app_id, safe='')}"
    try:
        resp = requests.post(update, json={'status': 'Deleting'}, headers={'Authorization': token},
                             timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-sub-app request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-sub-app returned {resp.status_code}')

    # 2. Does the app have a dev box?
    try:
        resp = requests.get(f"{base}/Prod/api/subscription/get-sub-app/{quote(subscription_id, safe='')}",
                            headers={'Authorization': token}, timeout=GET_APP_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'get-sub-app request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'get-sub-app returned {resp.status_code}')
    try:
        data = resp.json()
        dev_box = data.get('devBox')
        studio_app_id = data.get('id')
    except (ValueError, AttributeError):
        raise RuntimeError('get-sub-app did not return an app') from None
    if studio_app_id is not None and studio_app_id != app_id:
        raise RuntimeError('The subscription belongs to a different app than appId')
    url = dev_box.get('url') if isinstance(dev_box, dict) else None
    instance_id = dev_box.get('instanceId') if isinstance(dev_box, dict) else None
    if not url or not instance_id:
        return {'hasDevBox': False, 'hostname': None}
    match = DEV_BOX_URL_RE.fullmatch(url) if isinstance(url, str) else None
    if not match:
        raise RuntimeError('The dev box address in the studio is not one this launcher makes')
    hostname = match.group(1)

    # 3. The box deletes the app (its stack, then its repo in S3) in the background.
    try:
        resp = requests.post(f'https://{hostname}/dev-box/delete-app',
                             json={'token': token, 'repo': repo, 'gitBucket': git_bucket}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'dev-box/delete-app request failed: {type(e).__name__}') from None
    if resp.status_code != 202:
        raise RuntimeError(f'dev-box/delete-app returned {resp.status_code}: {resp.text[:1000]}')
    return {'hasDevBox': True, 'hostname': hostname}
