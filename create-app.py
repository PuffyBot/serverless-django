#!/usr/bin/env python3
"""Create a new serverless django app next to this repo by copying `sam-example`.

The new app is created in this folder's parent folder as `sam-<app name>`. Files that
`sam-example/.gitignore` (or any other git ignore rule) excludes are not copied, like git does.
A few places that name the app or its region are then changed, so the copy deploys as its own stack.

Inputs, from the command line or asked interactively:
  <app name>  lowercase letters, digits and single hyphens, starting with a letter. The app is sam-<app name>.
  <region>    us-west-2 (default) or us-east-1 or us-east-2 or us-west-1.
  --boundary  optional. The IAM managed policy to set as the permissions boundary of every IAM role in the app's
              template: a policy name (in the account that deploys the app) or a full policy ARN. The roles can then
              never do more than that policy allows. The app is then one that runs on a studio dev box, so the
              template also loses the permissions to look at, launch and terminate a dev box (get_dev_box_status,
              launch_dev_box and terminate_dev_box in admin_controller.py). Without it, template.yaml is left as it is.

Usage: ./create-app.py [app-name] [--region us-west-2|us-east-1|us-east-2|us-west-1] [--boundary policy-name-or-arn]
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE_NAME = 'sam-example'
DEFAULT_REGION = 'us-west-2'
# The dev box AMI of each region (an AMI exists in one region only).
DEV_BOX_AMI_IDS = {
    'us-west-1': 'ami-011e9bb9b3f72911b',
    'us-west-2': 'ami-0d36e3b3bcaacca44',
    'us-east-1': 'ami-0409adfd73411a8e7',
    'us-east-2': 'ami-0a274e19a7c1eef9d',
}
APP_NAME_RE = re.compile(r'^[a-z][a-z0-9]*(-[a-z0-9]+)*$')
BOUNDARY_NAME_RE = re.compile(r'^[A-Za-z0-9+=,.@_-]{1,128}$')               # an IAM policy name (no path)
BOUNDARY_ARN_RE = re.compile(r'^arn:aws:iam::[0-9]{12}:policy/[A-Za-z0-9+=,.@_/-]{1,512}$')
MAX_APP_NAME_LENGTH = 24  # keeps generated names (S3 buckets, IAM roles) inside their length limits


class UserError(Exception):
    """A problem to report without a traceback."""


def ask_inputs(args):
    app_name, region = args.app_name, args.region
    if not app_name:
        app_name = input('App name (the app will be called sam-<app name>): ').strip()
        if region is None:
            answer = input(f'Region [{DEFAULT_REGION}] ({" | ".join(DEV_BOX_AMI_IDS)}): ').strip()
            region = answer or DEFAULT_REGION
    return app_name, region or DEFAULT_REGION


def validate(app_name, region, boundary=None):
    if not APP_NAME_RE.fullmatch(app_name):
        raise UserError('The app name must be lowercase letters, digits and single hyphens, starting with a '
                        f'letter (got "{app_name}").')
    if len(app_name) > MAX_APP_NAME_LENGTH:
        raise UserError(f'The app name is too long ({len(app_name)} characters; the limit is {MAX_APP_NAME_LENGTH}).')
    if region not in DEV_BOX_AMI_IDS:
        raise UserError(f'The region must be one of: {", ".join(DEV_BOX_AMI_IDS)} (got "{region}").')
    if boundary is not None and not (BOUNDARY_NAME_RE.fullmatch(boundary) or BOUNDARY_ARN_RE.fullmatch(boundary)):
        raise UserError('--boundary must be an IAM policy name or a policy ARN (arn:aws:iam::<account>:policy/<name>)'
                        f' (got "{boundary}").')


def files_to_copy(source):
    """Every file git would consider part of the folder: tracked, plus untracked ones that are not ignored."""
    result = subprocess.run(['git', '-C', str(source), 'ls-files', '-co', '--exclude-standard', '-z'],
                            capture_output=True)
    if result.returncode != 0:
        raise UserError(f'Could not list the files of {source} with git:\n{result.stderr.decode().strip()}')
    names = [n for n in result.stdout.decode().split('\0') if n]
    return list(dict.fromkeys(names))


def copy_tree(source, target):
    for name in files_to_copy(source):
        src = source / name
        if not (src.exists() or src.is_symlink()):
            continue  # tracked but deleted in the working tree
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink():
            dst.symlink_to(src.readlink())
        else:
            shutil.copy2(src, dst)  # keeps the executable bit (deploy-frontend.sh)


def read(path):
    with open(path, encoding='utf-8', newline='') as f:  # newline='' keeps the file's line endings
        return f.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def replace_text(root, rel, old, new, expected=None):
    """Replace every `old` in a file. Fails if the count is not `expected` (or is zero when expected is None),
    which means the template changed and this script needs updating."""
    path = root / rel
    text = read(path)
    found = text.count(old)
    if found == 0 or (expected is not None and found != expected):
        raise UserError(f'{rel}: expected {expected if expected is not None else "at least 1"} '
                        f'occurrence(s) of {old!r}, found {found}.')
    write(path, text.replace(old, new))


def replace_line(root, rel, pattern, replacement):
    """Replace the one line matching `pattern` (a regex over a whole line)."""
    path = root / rel
    text, count = re.subn(pattern, lambda m: replacement, read(path), flags=re.M)
    if count != 1:
        raise UserError(f'{rel}: expected one line matching {pattern!r}, found {count}.')
    write(path, text)


# The part of MyAppPolicy in template.yaml that lets the app look at, launch and terminate a dev box.
DEV_BOX_PERMISSIONS_START = ("        # get_dev_box_status: find the dev-box-launcher stack's outputs and see whether the repo "
                             "was pushed\n")
DEV_BOX_PERMISSIONS_END = "        Version: '2012-10-17'\n"
DEV_BOX_PERMISSIONS_EXPECTED = ('cloudformation:DescribeStacks', 's3:ListBucket', 'states:StartExecution',
                                'states:DescribeExecution', 'states:StopExecution', 'lambda:InvokeFunction')


def remove_dev_box_permissions(root):
    """Delete the dev box statements (get_dev_box_status, launch_dev_box, terminate_dev_box) from MyAppPolicy in
    template.yaml. Fails if what is there is not exactly those statements, which means the template changed and
    this script needs updating."""
    path = root / 'template.yaml'
    text = read(path)
    start = text.find(DEV_BOX_PERMISSIONS_START)
    end = text.find(DEV_BOX_PERMISSIONS_END, start) if start >= 0 else -1
    if start < 0 or end < 0 or text.count(DEV_BOX_PERMISSIONS_START) != 1:
        raise UserError('template.yaml: could not find the dev box permissions of MyAppPolicy to remove.')
    block = text[start:end]
    if block.count('        - Action:') != 5 or any(a not in block for a in DEV_BOX_PERMISSIONS_EXPECTED):
        raise UserError('template.yaml: the dev box permissions of MyAppPolicy are not what this script expects to '
                        'remove (five statements: DescribeStacks, ListBucket, StartExecution, '
                        'DescribeExecution/StopExecution, InvokeFunction).')
    write(path, text[:start] + text[end:])


def set_permissions_boundary(root, boundary):
    """Add `PermissionsBoundary` to every AWS::IAM::Role in template.yaml. A name becomes an ARN in the deploying
    account (!Sub with the account id); an ARN is used as it is. Fails if there is no role to change, or a role
    already has a boundary, which means the template changed and this script needs updating."""
    value = (f'\"{boundary}\"' if boundary.startswith('arn:')
             else f'!Sub \"arn:${{AWS::Partition}}:iam::${{AWS::AccountId}}:policy/{boundary}\"')
    path = root / 'template.yaml'
    text = read(path)
    # `Type: AWS::IAM::Role`, then `Properties:` on the next line; the new key goes right under Properties.
    role = re.compile(r'^([ \t]*)Type: AWS::IAM::Role[ \t]*(\r?\n)([ \t]*)Properties:[ \t]*\r?\n', re.M)
    count = len(role.findall(text))
    if count == 0:
        raise UserError('template.yaml: found no AWS::IAM::Role with Properties to add the boundary to.')
    if 'PermissionsBoundary' in text:
        raise UserError('template.yaml already mentions PermissionsBoundary.')

    def add(m):
        newline, indent = m.group(2), m.group(3) + '  '
        return m.group(0) + f'{indent}PermissionsBoundary: {value}{newline}'
    write(path, role.sub(add, text))


def customize(root, name, region, boundary=None):
    app = f'sam-{name}'
    # 1. template.yaml: the description, its comment and the table names
    replace_text(root, 'template.yaml', SOURCE_NAME, app, expected=4)
    # The app may read its git remote's objects under <repo>/..., and the repo is named after the app folder
    # (git-push-s3.py uses the folder name), so the S3 permission must use the new name too.
    # With a boundary the template has no such permission (it is removed below), so there is nothing to rename.
    if boundary:
        remove_dev_box_permissions(root)
    else:
        replace_text(root, 'template.yaml', '"serverless-django/*"', f'"{app}/*"', expected=1)
    # 2. samconfig.toml
    replace_line(root, 'samconfig.toml', r'^stack_name = .*$', f'stack_name = "{app}"')
    replace_line(root, 'samconfig.toml', r'^s3_prefix = .*$', f's3_prefix = "{app}"')
    replace_line(root, 'samconfig.toml', r'^region = .*$', f'region = "{region}"')
    # 3. deploy-frontend.sh
    replace_text(root, 'deploy-frontend.sh', f'-{SOURCE_NAME}', f'-{app}', expected=1)
    replace_text(root, 'deploy-frontend.sh', f'-{DEFAULT_REGION}', f'-{region}', expected=1)
    # 3b. local-backend.sh: the same defaults
    replace_text(root, 'local-backend.sh', f'-{SOURCE_NAME}', f'-{app}', expected=1)
    replace_text(root, 'local-backend.sh', f'-{DEFAULT_REGION}', f'-{region}', expected=1)
    # 4./5. frontend package name
    replace_text(root, 'frontend/package.json', f'{SOURCE_NAME}-frontend', f'{app}-frontend')
    replace_text(root, 'frontend/package-lock.json', f'{SOURCE_NAME}-frontend', f'{app}-frontend')
    # 6. coding agent region (Bedrock)
    replace_line(root, 'coding-agent/server.py', r'^REGION = .*$', f'REGION = "{region}"')
    # 7. admin script
    replace_line(root, 'backend/create_admin.py', r'^DEFAULT_REGION = .*$', f"DEFAULT_REGION = '{region}'")
    # 8. DynamoDB table name
    replace_text(root, 'backend/app/models/user_model.py', f"TableName = '{SOURCE_NAME}.users'",
                 f"TableName = '{app}.users'", expected=1)
    replace_text(root, 'backend/app/models/s3_file_model.py', f"TableName = '{SOURCE_NAME}.s3-files'",
                 f"TableName = '{app}.s3-files'", expected=1)
    # 9. DynamoDB region
    # The SSM parameters holding the app's settings: /<app>/<NAME> (template.yaml names them after the stack)
    replace_text(root, 'backend/app/services/config_service.py', f"PREFIX = '/{SOURCE_NAME}/'",
                 f"PREFIX = '/{app}/'", expected=1)
    replace_text(root, 'backend/app/services/config_service.py', f"REGION = '{DEFAULT_REGION}'",
                 f"REGION = '{region}'", expected=1)
    replace_text(root, 'backend/app/services/dynamo_service.py', f"region='{DEFAULT_REGION}'",
                 f"region='{region}'", expected=4)
    # 10. admin controller
    controller = 'backend/app/controllers/admin_controller.py'
    replace_line(root, controller, r'^STACK_NAME = .*$', f"STACK_NAME = '{app}'")
    replace_line(root, controller, r'^REPO_NAME = .*$', f"REPO_NAME = '{app}'")
    replace_line(root, controller, r'^DEV_BOX_AMI_ID = .*$', f"DEV_BOX_AMI_ID = '{DEV_BOX_AMI_IDS[region]}'")
    replace_text(root, controller, f"or '{DEFAULT_REGION}'", f"or '{region}'", expected=1)  # BEDROCK_REGION
    # 11. the permissions boundary of the app's roles (only when asked for; the dev box permissions went above)
    if boundary:
        set_permissions_boundary(root, boundary)


def main():
    parser = argparse.ArgumentParser(description='Create sam-<app name> next to this repo from sam-example.')
    parser.add_argument('app_name', nargs='?', help='lowercase app name; the app is called sam-<app name>')
    parser.add_argument('--region', choices=list(DEV_BOX_AMI_IDS), help=f'default {DEFAULT_REGION}')
    parser.add_argument('--boundary', metavar='POLICY',
                        help='IAM policy (name or ARN) to set as the permissions boundary of the roles in template.yaml')
    args = parser.parse_args()

    here = Path(__file__).resolve().parent
    source = here / SOURCE_NAME
    try:
        if not source.is_dir():
            raise UserError(f'{source} does not exist.')
        app_name, region = ask_inputs(args)
        validate(app_name, region, args.boundary)
        target = here.parent / f'sam-{app_name}'
        if target.exists():
            raise UserError(f'{target} already exists. Choose another name or remove it first.')

        target.mkdir()
        try:
            copy_tree(source, target)
            customize(target, app_name, region, args.boundary)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)  # do not leave a half-made app behind
            raise
    except UserError as e:
        print(f'Error: {e}', file=sys.stderr)
        sys.exit(1)

    print(f'Created {target} (stack sam-{app_name}, region {region}, repo name sam-{app_name}).')
    if args.boundary:
        print(f'The roles in template.yaml have the permissions boundary {args.boundary}; it must exist before deploying.')
    print('Next:')
    print(f'  cd {target}')
    print('  sam build && sam deploy')
    print('  ./deploy-frontend.sh')
    print('  ./git-push-s3.py            # push the code to the git bucket (needs the dev-box-launcher stack)')


if __name__ == '__main__':
    main()
