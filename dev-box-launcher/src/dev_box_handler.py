import hashlib
import json
import os
import re
import boto3
import time
from datetime import datetime, timezone
import requests
from botocore.exceptions import ClientError


_ec2_client = None


def _ec2():
    global _ec2_client
    if _ec2_client is None:
        _ec2_client = boto3.client('ec2')
    return _ec2_client


def handle_ip_allocation(event, context):
    """Allocate an Elastic IP for a dev box and return its allocation id.

    Input:  {"name": "<stable box name>"}  (optional but recommended)
    Output: {"allocationId": "eipalloc-...", "publicIp": "1.2.3.4", "hostname": "1-2-3-4.sslip.io"}

    If `name` is given, the address is tagged DevBox=<name>, and a retry (for example a Step Functions
    retry) returns the address already allocated for that name instead of allocating, and paying for,
    a second one.
    """
    name = (event or {}).get('name')
    if name is not None and not (isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9._-]{1,64}', name)):
        raise ValueError('name must be 1-64 characters of letters, digits, ".", "_" or "-"')

    ec2 = _ec2()
    if name:
        existing = ec2.describe_addresses(Filters=[{'Name': 'tag:DevBox', 'Values': [name]}])['Addresses']
        if existing:
            return _ip_result(existing[0]['AllocationId'], existing[0]['PublicIp'])

    tags = [{'Key': 'Name', 'Value': f'dev-box-{name}' if name else 'dev-box'}]
    if name:
        tags.append({'Key': 'DevBox', 'Value': name})
    resp = ec2.allocate_address(
        Domain='vpc',
        TagSpecifications=[{'ResourceType': 'elastic-ip', 'Tags': tags}])
    return _ip_result(resp['AllocationId'], resp['PublicIp'])


def _ip_result(allocation_id, public_ip):
    return {
        'allocationId': allocation_id,
        'publicIp': public_ip,
        'hostname': public_ip.replace('.', '-') + '.sslip.io',
    }


USER_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'user-data.sh')
ALLOCATION_ID_RE = re.compile(r'eipalloc-[0-9a-f]{8,17}')
AMI_ID_RE = re.compile(r'ami-[0-9a-f]{8,17}')
# Both values are written into a shell script as double-quoted strings, so accept only plain URL characters.
API_SERVER_RE = re.compile(r'https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?')


def _render_user_data(allocation_id, prod_api_server):
    """Fill ALLOC_ID and PROD_API_SERVER into user-data.sh."""
    with open(USER_DATA_PATH, encoding='utf-8') as f:
        script = f.read()
    for var, value in (('ALLOC_ID', allocation_id), ('PROD_API_SERVER', prod_api_server)):
        script, count = re.subn(rf'^{var}=".*"$', lambda m: f'{var}="{value}"', script, count=1, flags=re.M)
        if count != 1:
            raise RuntimeError(f'user-data.sh has no {var}="..." line to fill in')
    return script


def _default_vpc_id(ec2):
    vpcs = ec2.describe_vpcs(Filters=[{'Name': 'isDefault', 'Values': ['true']}])['Vpcs']
    if not vpcs:
        raise RuntimeError('No default VPC in this region')
    return vpcs[0]['VpcId']


def _ensure_security_group(ec2, vpc_id, allocation_id, tags):
    """Security group: inbound 80 and 443 only (no SSH; use SSM Session Manager). Reuses the group on a retry."""
    group_name = f'dev-box-{allocation_id}'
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
    rules = [
        (80, '0.0.0.0/0', 'HTTP (certificate issuance, redirect)'),
        (443, '0.0.0.0/0', 'HTTPS'),
    ]
    for port, cidr, label in rules:
        try:
            ec2.authorize_security_group_ingress(GroupId=group_id, IpPermissions=[
                {'IpProtocol': 'tcp', 'FromPort': port, 'ToPort': port,
                 'IpRanges': [{'CidrIp': cidr, 'Description': label}]}])
        except ClientError as e:
            if e.response['Error']['Code'] != 'InvalidPermission.Duplicate':
                raise
    return group_id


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


_iam_client = None
_cfn_client = None
STACK_NAME_RE = re.compile(r'[A-Za-z][A-Za-z0-9-]{0,127}')
POLICY_ARN_RE = re.compile(r'arn:aws[a-z-]*:iam::[0-9]{12}:policy/[A-Za-z0-9+=,.@_/-]{1,512}')
ROLE_ARN_RE = re.compile(r'arn:aws[a-z-]*:iam::[0-9]{12}:role/[A-Za-z0-9+=,.@_/-]{1,512}')
EC2_TRUST_POLICY = json.dumps({
    'Version': '2012-10-17',
    'Statement': [{'Effect': 'Allow', 'Principal': {'Service': 'ec2.amazonaws.com'}, 'Action': 'sts:AssumeRole'}],
})
MAX_INLINE_POLICY_CHARS = 10240  # IAM's limit for all inline policies of one role (whitespace not counted)


def _iam():
    global _iam_client
    if _iam_client is None:
        _iam_client = boto3.client('iam')
    return _iam_client


def _cfn():
    global _cfn_client
    if _cfn_client is None:
        _cfn_client = boto3.client('cloudformation')
    return _cfn_client


def _get_app_policy_arn(stack_name):
    """The MyAppPolicyArn output of the app stack: a managed policy holding the app's permissions."""
    try:
        stacks = _cfn().describe_stacks(StackName=stack_name)['Stacks']
    except ClientError as e:
        raise RuntimeError(f'Cannot read stack {stack_name}: {_error_code(e)}') from None
    for output in stacks[0].get('Outputs', []):
        if output['OutputKey'] == 'MyAppPolicyArn':
            if not POLICY_ARN_RE.fullmatch(output['OutputValue']):
                raise RuntimeError(f'Stack {stack_name} has an unexpected MyAppPolicyArn: {output["OutputValue"]}')
            return output['OutputValue']
    raise RuntimeError(f'Stack {stack_name} has no MyAppPolicyArn output; deploy the latest app template first')


def _read_role_policies(iam, role_name):
    """(inline policies {name: document}, managed policy ARNs) attached to a role."""
    inline = {}
    for page in iam.get_paginator('list_role_policies').paginate(RoleName=role_name):
        for policy_name in page['PolicyNames']:
            inline[policy_name] = iam.get_role_policy(RoleName=role_name, PolicyName=policy_name)['PolicyDocument']
    managed = []
    for page in iam.get_paginator('list_attached_role_policies').paginate(RoleName=role_name):
        managed += [p['PolicyArn'] for p in page['AttachedPolicies']]
    return inline, managed


def _ensure_instance_profile_with_combined_role(role_name, tags, source_roles, extra_managed_policy_arns=()):
    """Create (or update, on a retry) a role with a copy of the policies of every role in source_roles, plus
    the given managed policies attached by reference, and an instance profile with the same name containing it.
    source_roles is {label: role name}. A managed policy attached by reference follows later changes to the
    policy; the copied policies do not. Returns (role ARN, instance profile name)."""
    iam = _iam()
    inline, managed = {}, []
    for label, source in source_roles.items():
        source_inline, source_managed = _read_role_policies(iam, source)
        for policy_name, document in source_inline.items():
            inline[f'{label}-{policy_name}'[:128]] = document   # the label keeps names from clashing
        managed += [arn for arn in source_managed if arn not in managed]
    managed += [arn for arn in extra_managed_policy_arns if arn not in managed]

    total = sum(len(json.dumps(doc, separators=(',', ':'))) for doc in inline.values())
    if total > MAX_INLINE_POLICY_CHARS:
        raise RuntimeError(f'The combined inline policies are {total} characters; IAM allows {MAX_INLINE_POLICY_CHARS}')

    try:
        role_arn = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=EC2_TRUST_POLICY, Tags=tags,
                                   Description='Dev box: combined permissions of the dev box role and the app role'
                                   )['Role']['Arn']
    except ClientError as e:
        if _error_code(e) != 'EntityAlreadyExists':
            raise
        role_arn = iam.get_role(RoleName=role_name)['Role']['Arn']   # a retry
    for policy_name, document in inline.items():
        iam.put_role_policy(RoleName=role_name, PolicyName=policy_name, PolicyDocument=json.dumps(document))
    for policy_arn in managed:
        iam.attach_role_policy(RoleName=role_name, PolicyArn=policy_arn)

    try:
        iam.create_instance_profile(InstanceProfileName=role_name, Tags=tags)
    except ClientError as e:
        if _error_code(e) != 'EntityAlreadyExists':
            raise
    profile = iam.get_instance_profile(InstanceProfileName=role_name)['InstanceProfile']
    if not any(r['RoleName'] == role_name for r in profile.get('Roles', [])):
        iam.add_role_to_instance_profile(InstanceProfileName=role_name, RoleName=role_name)
    return role_arn, role_name


def _run_instances_when_profile_ready(ec2, **kwargs):
    """New IAM roles and profiles take a few seconds to become usable by EC2, so retry while it says they are not."""
    for attempt in range(18):
        try:
            return ec2.run_instances(**kwargs)
        except ClientError as e:
            message = e.response.get('Error', {}).get('Message', '').lower()
            about_profile = 'instance profile' in message or 'iaminstanceprofile' in message
            if _error_code(e) != 'InvalidParameterValue' or not about_profile or attempt == 17:
                raise
            time.sleep(5)


def _client_token(allocation_id, execution_name):
    """The RunInstances idempotency token: the same for retries within one execution, new for each launch.

    EC2 remembers a token for a while after its instance is gone, and a box relaunched under the same name
    gets the same Elastic IP, so the allocation id alone would make a relaunch fail with
    IdempotentParameterMismatch (or, if nothing else changed, return the old instance). Tokens are at most 64
    characters, so the execution name is hashed.
    """
    if not execution_name:
        return allocation_id
    return f'{allocation_id}-{hashlib.sha256(execution_name.encode()).hexdigest()[:32]}'


def handle_ec2_creation(event, context):
    """Launch the dev box instance.

    Input:  {"allocationId": "eipalloc-...", "amiId": "ami-...", "prodApiServer": "https://...",
             "stack": "<app stack name>", "name": "<box name>" (optional),
             "executionName": "<the Step Functions execution name>" (optional, makes each launch distinct)}
            (the output of handle_ip_allocation plus the rest; extra fields are passed through)
    Output: the input plus {"instanceId", "securityGroupId", "roleArn", "instanceProfileName"}. The instance is
            still starting; the user-data script attaches the Elastic IP, then configures Caddy and the files.

    The instance runs with a new role dev-box-<allocationId>: a copy of the dev box role's policies
    (DEV_BOX_ROLE_NAME) plus the app stack's managed policy (its MyAppPolicyArn output) attached by reference,
    so later updates to that policy reach running boxes.

    Safe to retry: the instance's idempotency token comes from the allocation id and the execution name (see
    _client_token), and the security group is looked up by name before it is created.
    """
    event = event or {}
    allocation_id = event.get('allocationId')
    ami_id = event.get('amiId')
    prod_api_server = event.get('prodApiServer')
    stack_name = event.get('stack')
    name = event.get('name')
    execution_name = event.get('executionName')
    if not isinstance(allocation_id, str) or not ALLOCATION_ID_RE.fullmatch(allocation_id):
        raise ValueError('allocationId must look like eipalloc-0123456789abcdef0')
    if not isinstance(ami_id, str) or not AMI_ID_RE.fullmatch(ami_id):
        raise ValueError('amiId must look like ami-0123456789abcdef0')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    if not isinstance(stack_name, str) or not STACK_NAME_RE.fullmatch(stack_name):
        raise ValueError('stack must be the name of the app CloudFormation stack')
    if name is not None and not (isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9._-]{1,64}', name)):
        raise ValueError('name must be 1-64 characters of letters, digits, ".", "_" or "-"')
    if execution_name is not None and not (isinstance(execution_name, str) and 0 < len(execution_name) <= 256):
        raise ValueError('executionName must be a non-empty string')

    instance_type = os.environ['INSTANCE_TYPE']
    volume_gb = int(os.environ['VOLUME_SIZE_GB'])
    dev_box_role = os.environ['DEV_BOX_ROLE_NAME']

    tags = [{'Key': 'Name', 'Value': f'dev-box-{name}' if name else f'dev-box-{allocation_id}'}]
    if name:
        tags.append({'Key': 'DevBox', 'Value': name})

    user_data = _render_user_data(allocation_id, prod_api_server)
    app_policy_arn = _get_app_policy_arn(stack_name)
    role_arn, instance_profile = _ensure_instance_profile_with_combined_role(
        f'dev-box-{allocation_id}', tags, {'DevBoxRole': dev_box_role}, [app_policy_arn])

    ec2 = _ec2()
    security_group_id = _ensure_security_group(ec2, _default_vpc_id(ec2), allocation_id, tags)
    resp = _run_instances_when_profile_ready(
        ec2,
        ImageId=ami_id,
        InstanceType=instance_type,
        MinCount=1, MaxCount=1,
        SecurityGroupIds=[security_group_id],
        IamInstanceProfile={'Name': instance_profile},
        BlockDeviceMappings=_root_volume(ec2, ami_id, volume_gb),
        UserData=user_data,  # boto3 base64-encodes this
        # IMDSv2 only. Hop limit 1 keeps containers on the box from reaching the instance credentials.
        MetadataOptions={'HttpTokens': 'required', 'HttpEndpoint': 'enabled', 'HttpPutResponseHopLimit': 1},
        ClientToken=_client_token(allocation_id, execution_name),
        TagSpecifications=[{'ResourceType': rt, 'Tags': tags} for rt in ('instance', 'volume')],
    )
    return {**event, 'instanceId': resp['Instances'][0]['InstanceId'], 'securityGroupId': security_group_id,
            'roleArn': role_arn, 'instanceProfileName': instance_profile}


HOSTNAME_RE = re.compile(r'[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?')
REQUEST_TIMEOUT = 10
# How long after the execution started the box may still fail TLS before CheckEc2 gives up. Longer than the
# box's boot plus its Caddy certificate watchdog (see user-data.sh), so it only fires once that has given up.
CERT_DEADLINE_SECONDS = 30 * 60   # the watchdog takes up to ~20 minutes when each restart waits RESTART_AFTER_SECONDS


class CertificateNotObtained(Exception):
    """The dev box still has no TLS certificate long after it was launched."""


def _seconds_since(iso_time):
    """Seconds since an ISO 8601 time such as Step Functions' $$.Execution.StartTime, or None if unparsable."""
    try:
        started = datetime.fromisoformat(iso_time.replace('Z', '+00:00'))
    except (AttributeError, TypeError, ValueError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - started).total_seconds()


def handle_check_ec2(event, context):
    """Check whether the new dev box is serving, and if so report it to the prod API.

    Input:  {"hostname", "token", "repo", "prodApiServer", "instanceId", "roleArn" (optional),
             "startTime" (optional: the execution's start time)}
    Output: True once the box answered 200 and the prod API was updated, otherwise False
            (the Step Function calls this repeatedly until it returns True).
    Raises CertificateNotObtained if TLS still fails CERT_DEADLINE_SECONDS after startTime, so the execution
    fails with that reason instead of polling until its timeout.
    """
    event = event or {}
    hostname = event.get('hostname')
    token = event.get('token')
    repo = event.get('repo')
    prod_api_server = event.get('prodApiServer')
    instance_id = event.get('instanceId')
    role_arn = event.get('roleArn')
    start_time = event.get('startTime')
    if not isinstance(hostname, str) or not HOSTNAME_RE.fullmatch(hostname):
        raise ValueError('hostname must be a plain host name')
    if role_arn is not None and not (isinstance(role_arn, str) and ROLE_ARN_RE.fullmatch(role_arn)):
        raise ValueError('roleArn must be an IAM role ARN')
    if not isinstance(token, str) or not token or not isinstance(repo, str) or not repo:
        raise ValueError('token and repo are required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')

    url = f'https://{hostname}'
    # The box is expected to be unreachable while it boots, installs its certificate, and starts the
    # dev-box server, so connection, TLS and timeout errors just mean "not ready yet". TLS verification
    # stays on: an invalid certificate is also "not ready". But a TLS error long after launch means Caddy
    # never got a certificate (and its watchdog on the box gave up), which polling will not fix.
    try:
        resp = requests.post(f'{url}/dev-box/status', json={'token': token, 'repo': repo},
                             timeout=REQUEST_TIMEOUT)
    except requests.exceptions.SSLError as e:
        elapsed = _seconds_since(start_time)
        if elapsed is not None and elapsed > CERT_DEADLINE_SECONDS:
            raise CertificateNotObtained(
                f'{hostname} still has no valid TLS certificate {int(elapsed // 60)} minutes after launch '
                f'({type(e).__name__}). Check `journalctl -u caddy` and `journalctl -u caddy-cert-watchdog` '
                f'on instance {instance_id}.') from None
        return False
    except requests.RequestException:
        return False
    if resp.status_code != 200:
        return False

    try:
        resp = requests.post(
            f'{prod_api_server.rstrip("/")}/Prod/api/admin/update-dev-box-info',
            json={'status': 'Setting up', 'url': url, 'instanceId': instance_id,
                  **({'roleArn': role_arn} if role_arn else {})},
            headers={'Authorization': token},
            timeout=REQUEST_TIMEOUT)
    except requests.RequestException:
        return False
    return resp.status_code == 200


SERVICE_KEYS = ('frontendService', 'backendService', 'codingAgentService')
STATUS_POLL_SECONDS = 10
SETUP_REQUEST_MAX_SECONDS = 600  # the box's setup call may clone the repo, which can take minutes
SAFETY_MARGIN_SECONDS = 30       # stop waiting this long before the Lambda timeout, so we can fail cleanly


def handle_dev_box_setup(event, context):
    """Set up the dev box (clone the repo, start the services), wait for it, then mark it Ready.

    Input:  {"hostname", "token", "repo", "prodApiServer"}
            (the git bucket comes from the GIT_BUCKET environment variable, set by the template)
    Output: {"status": "Ready", "url": "https://<hostname>"}
    Raises if setup fails, a service fails or is missing, the wait runs out of time, or the final
    update is rejected, so the Step Function can retry or catch. It is safe to run again: the box's
    setup endpoint skips an existing clone and only restarts services whose directory changed.
    """
    event = event or {}
    hostname = event.get('hostname')
    token = event.get('token')
    repo = event.get('repo')
    git_bucket = os.environ.get('GIT_BUCKET')
    prod_api_server = event.get('prodApiServer')
    if not isinstance(hostname, str) or not HOSTNAME_RE.fullmatch(hostname):
        raise ValueError('hostname must be a plain host name')
    for field, value in (('token', token), ('repo', repo)):
        if not isinstance(value, str) or not value:
            raise ValueError(f'{field} is required')
    if not git_bucket:
        raise RuntimeError('GIT_BUCKET is not configured on this function')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')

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

    # 3. Tell the prod API the box is ready.
    try:
        resp = requests.post(f'{prod_api_server.rstrip("/")}/Prod/api/admin/update-dev-box-info',
                             json={'status': 'Ready'}, headers={'Authorization': token},
                             timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-dev-box-info request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-dev-box-info returned {resp.status_code}')
    return {'status': 'Ready', 'url': url}


INSTANCE_ID_RE = re.compile(r'i-[0-9a-f]{8,17}')
SSLIP_HOST_RE = re.compile(r'(\d{1,3})-(\d{1,3})-(\d{1,3})-(\d{1,3})\.sslip\.io')
OWNED_NAME_PREFIX = 'dev-box-'  # every resource this launcher creates has Name=dev-box-...


def _is_ours(tags):
    return any(t['Key'] == 'Name' and t['Value'].startswith(OWNED_NAME_PREFIX) for t in tags or [])


def _error_code(e):
    return e.response.get('Error', {}).get('Code')


def handle_dev_box_tear_down(event, context):
    """Tear down a dev box: mark it Terminating, terminate the instance, delete its security group and
    its IAM role and instance profile, and release its Elastic IP.

    Input:  {"token", "prodApiServer", "instanceId", "devBoxUrl", "roleArn" (optional)}
    Output: {"instanceId", "securityGroupsDeleted": [...], "roleDeleted": "<role name>" | null,
             "addressesReleased": [...]}
    Finally posts {status: "Terminated", instanceId: null, url: null} to the prod API.

    Only resources this launcher created (Name tag starting "dev-box-") are touched, so a wrong id cannot
    remove something else. Safe to run again after a partial failure: steps that are already done are skipped.
    """
    event = event or {}
    token = event.get('token')
    prod_api_server = event.get('prodApiServer')
    instance_id = event.get('instanceId')
    dev_box_url = event.get('devBoxUrl')
    role_arn = event.get('roleArn')
    if not isinstance(token, str) or not token:
        raise ValueError('token is required')
    if not isinstance(prod_api_server, str) or not API_SERVER_RE.fullmatch(prod_api_server):
        raise ValueError('prodApiServer must be an https:// URL')
    if not isinstance(instance_id, str) or not INSTANCE_ID_RE.fullmatch(instance_id):
        raise ValueError('instanceId must look like i-0123456789abcdef0')
    if not isinstance(dev_box_url, str):
        raise ValueError('devBoxUrl is required')
    role_name = None
    if role_arn:
        if not isinstance(role_arn, str) or not ROLE_ARN_RE.fullmatch(role_arn):
            raise ValueError('roleArn must be an IAM role ARN')
        role_name = role_arn.split('/')[-1]
        if not role_name.startswith(OWNED_NAME_PREFIX):   # checked now, before anything is destroyed
            raise ValueError(f'roleArn is not a dev box role (its name must start with {OWNED_NAME_PREFIX})')

    # 1. Tell the prod API first. If this is rejected (for example the token is not an admin's),
    #    stop before anything is destroyed.
    try:
        _update_dev_box_info(prod_api_server, token, {'status': 'Terminating'})
    except RuntimeError as e:
        raise RuntimeError(f'{e}; nothing was terminated') from None

    ec2 = _ec2()

    # 2. Find what belongs to this box, and refuse anything that is not ours.
    security_group_ids = []
    try:
        reservations = ec2.describe_instances(InstanceIds=[instance_id])['Reservations']
        instance = reservations[0]['Instances'][0] if reservations else None
    except ClientError as e:
        if _error_code(e) != 'InvalidInstanceID.NotFound':
            raise
        instance = None  # already gone; clean up whatever else we can identify
    if instance is not None:
        if not _is_ours(instance.get('Tags')):
            raise RuntimeError(f'{instance_id} was not created by the dev box launcher; refusing to terminate it')
        security_group_ids = [g['GroupId'] for g in instance.get('SecurityGroups', [])]

    allocations = {}  # allocation id -> public ip
    lookups = [{'Filters': [{'Name': 'instance-id', 'Values': [instance_id]}]}]
    host = re.fullmatch(r'https://([^/:]+)/?', dev_box_url)
    sslip = SSLIP_HOST_RE.fullmatch(host.group(1)) if host else None
    if sslip:
        # Covers a box whose Elastic IP was never attached (the user-data script did not get that far).
        lookups.append({'PublicIps': ['.'.join(sslip.groups())]})
    for lookup in lookups:
        try:
            addresses = ec2.describe_addresses(**lookup)['Addresses']
        except ClientError as e:
            if _error_code(e) in ('InvalidAddress.NotFound', 'InvalidParameterValue'):
                continue  # not an Elastic IP of this account any more
            raise
        for a in addresses:
            attached_elsewhere = a.get('InstanceId') and a['InstanceId'] != instance_id
            if _is_ours(a.get('Tags')) and not attached_elsewhere:
                allocations[a['AllocationId']] = a['PublicIp']

    # 3. Terminate the instance and wait; the security group and address are in use until it is gone.
    if instance is not None:
        ec2.terminate_instances(InstanceIds=[instance_id])
        ec2.get_waiter('instance_terminated').wait(
            InstanceIds=[instance_id], WaiterConfig={'Delay': 5, 'MaxAttempts': 90})

    # 4. Delete the security group(s) created for this box. Network interfaces can take a moment to detach.
    deleted_groups = []
    groups = []
    if security_group_ids:
        try:
            groups = ec2.describe_security_groups(GroupIds=security_group_ids)['SecurityGroups']
        except ClientError as e:
            if _error_code(e) != 'InvalidGroup.NotFound':
                raise  # NotFound: a repeat run after they were deleted
    for group in groups:
        if not (_is_ours(group.get('Tags')) and group['GroupName'].startswith(OWNED_NAME_PREFIX)):
            continue
        for attempt in range(12):
            try:
                ec2.delete_security_group(GroupId=group['GroupId'])
                deleted_groups.append(group['GroupId'])
                break
            except ClientError as e:
                code = _error_code(e)
                if code == 'InvalidGroup.NotFound':
                    break
                if code != 'DependencyViolation' or attempt == 11:
                    raise
                time.sleep(5)

    # 5. Delete the box's IAM role and instance profile. The instance is gone, so nothing uses them any more.
    deleted_role = _delete_box_role(role_name) if role_name else None

    # 6. Release the Elastic IP(s). The address is free once the terminated instance has let go of it.
    released = []
    for allocation_id, public_ip in allocations.items():
        for attempt in range(12):
            try:
                ec2.release_address(AllocationId=allocation_id)
                released.append(public_ip)
                break
            except ClientError as e:
                code = _error_code(e)
                if code == 'InvalidAllocationID.NotFound':
                    break
                if code not in ('InvalidIPAddress.InUse', 'AuthFailure') or attempt == 11:
                    raise
                time.sleep(5)

    # 7. Everything is gone: clear the box's details in the prod API.
    _update_dev_box_info(prod_api_server, token,
                         {'status': 'Terminated', 'instanceId': None, 'url': None, 'roleArn': None})

    return {'instanceId': instance_id, 'securityGroupsDeleted': deleted_groups, 'roleDeleted': deleted_role,
            'addressesReleased': released}


def _delete_box_role(role_name):
    """Delete a dev box role and its same-named instance profile. Returns the role name, or None if it was already gone."""
    iam = _iam()
    try:
        role = iam.get_role(RoleName=role_name)['Role']
    except ClientError as e:
        if _error_code(e) == 'NoSuchEntity':
            return None
        raise
    if not _is_ours(role.get('Tags')):
        raise RuntimeError(f'{role_name} was not created by the dev box launcher; refusing to delete it')

    try:   # the profile first: a role cannot be deleted while it is in a profile
        profile = iam.get_instance_profile(InstanceProfileName=role_name)['InstanceProfile']
        for member in profile.get('Roles', []):
            iam.remove_role_from_instance_profile(InstanceProfileName=role_name, RoleName=member['RoleName'])
        iam.delete_instance_profile(InstanceProfileName=role_name)
    except ClientError as e:
        if _error_code(e) != 'NoSuchEntity':
            raise
    for page in iam.get_paginator('list_role_policies').paginate(RoleName=role_name):
        for policy_name in page['PolicyNames']:
            iam.delete_role_policy(RoleName=role_name, PolicyName=policy_name)
    for page in iam.get_paginator('list_attached_role_policies').paginate(RoleName=role_name):
        for policy in page['AttachedPolicies']:
            iam.detach_role_policy(RoleName=role_name, PolicyArn=policy['PolicyArn'])
    iam.delete_role(RoleName=role_name)
    return role_name


def _update_dev_box_info(prod_api_server, token, payload):
    """POST to the prod API's update-dev-box-info; raises RuntimeError unless it answers 200."""
    try:
        resp = requests.post(f'{prod_api_server.rstrip("/")}/Prod/api/admin/update-dev-box-info',
                             json=payload, headers={'Authorization': token}, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f'update-dev-box-info request failed: {type(e).__name__}') from None
    if resp.status_code != 200:
        raise RuntimeError(f'update-dev-box-info returned {resp.status_code}')

