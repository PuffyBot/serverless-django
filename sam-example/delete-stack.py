#!/usr/bin/env python3
"""Delete this app's CloudFormation stack, including its S3 buckets.

`sam delete` cannot remove an S3 bucket that still holds files: the frontend bucket (the built frontend) and
the S3 files bucket (what users uploaded, such as avatars). So this script:

1. finds the buckets in the stack's FrontendBucketName and S3FilesBucketName outputs,
2. empties them,
3. runs `sam delete` to delete the stack (and SAM's uploaded deployment files), and
4. if this folder is a git repository with an S3 remote (s3:// or s3+zip://), deletes that repo from the
   S3 bucket (everything under s3://<bucket>/<repo>/), but only after the stack was deleted. Your local
   repository is not touched. An app that lives inside a larger git repository is left alone.

The stack name and region come from samconfig.toml in this folder, and can be overridden.
Deleting the stack is permanent: it also deletes the app's DynamoDB tables and all their data, and the
files users uploaded.

Needs: the AWS CLI and the SAM CLI, with credentials for the account the app is deployed in
(and for the account of the S3 git bucket, if it is another one: use --profile).

Usage: ./delete-stack.py [--stack-name NAME] [--region REGION] [--profile PROFILE] [--yes]
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:
    tomllib = None

# The stack outputs that name the buckets to empty before deleting the stack, and what each holds.
BUCKET_OUTPUTS = [('FrontendBucketName', 'frontend'), ('S3FilesBucketName', 'uploaded files')]
BUCKET_RE = re.compile(r'^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$')


def fail(message):
    print(f'Error: {message}', file=sys.stderr)
    sys.exit(1)


def read_samconfig(folder):
    """stack_name and region from samconfig.toml (the [default.global.parameters] section)."""
    path = folder / 'samconfig.toml'
    if not path.exists():
        return {}
    text = path.read_text(encoding='utf-8')
    if tomllib:
        try:
            params = tomllib.loads(text).get('default', {}).get('global', {}).get('parameters', {})
            return {k: params[k] for k in ('stack_name', 'region') if k in params}
        except ValueError:
            return {}
    found = {}  # old Python without tomllib: the first matching line is in the global section
    for key in ('stack_name', 'region'):
        match = re.search(rf'^{key}\s*=\s*"([^"]+)"', text, flags=re.M)
        if match:
            found[key] = match.group(1)
    return found


# s3://[profile@]bucket/prefix and s3+zip://... : the remote URLs git-remote-s3 understands
S3_REMOTE = re.compile(r'^s3(?:\+zip)?://(?:(?P<profile>[^@/]+)@)?(?P<bucket>[a-z0-9][a-z0-9.-]{1,61}[a-z0-9])'
                       r'(?:/(?P<prefix>.*))?$')
PREFIX_RE = re.compile(r'^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$')


def git_out(args, cwd):
    result = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    return result.returncode, result.stdout.strip()


def find_s3_repos(folder):
    """The S3 repos this folder's git remotes point at: ([{bucket, prefix, profile}], note or None).

    Only when this folder is itself the root of its git repository. An app inside a bigger repo (such as
    sam-example inside serverless-django) shares that repo's remote with other things, so it is skipped."""
    if not shutil.which('git'):
        return [], None
    code, top = git_out(['rev-parse', '--show-toplevel'], folder)
    if code != 0:
        return [], None
    code, out = git_out(['config', '--get-regexp', r'^remote\..*\.(url|pushurl)$'], folder)
    urls = [line.split(None, 1)[1] for line in out.splitlines() if ' ' in line] if code == 0 else []
    repos, skipped = {}, []
    for url in dict.fromkeys(urls):
        match = S3_REMOTE.match(url)
        if not match:
            continue
        prefix = (match.group('prefix') or '').strip('/')
        if not PREFIX_RE.match(prefix) or any(part in ('.', '..') for part in prefix.split('/')):
            skipped.append(url)   # a bucket root or an odd path: too broad to delete safely
            continue
        repos[(match.group('bucket'), prefix)] = match.group('profile')
    if not repos and not skipped:
        return [], None
    if Path(top).resolve() != folder:
        return [], f'This app is inside a larger git repository ({top}); its S3 remote is left alone.'
    note = ('Not deleting these S3 remotes (no repository folder in the path): ' + ', '.join(skipped)
            if skipped else None)
    return [{'bucket': b, 'prefix': p, 'profile': prof} for (b, p), prof in repos.items()], note


def count_objects(aws, bucket, prefix):
    """How many files are under s3://bucket/prefix/ (the trailing slash keeps `repo` from matching `repo-2`)."""
    result = aws.run(['s3', 'ls', f's3://{bucket}/{prefix}/', '--recursive', '--summarize'], check=False)
    match = re.search(r'Total Objects:\s*(\d+)', result.stdout)
    if match:
        return int(match.group(1))
    if result.returncode in (0, 1) and not result.stderr.strip():   # `aws s3 ls` exits 1 when nothing matches
        return 0
    fail(f'Could not list s3://{bucket}/{prefix}/:\n{result.stderr.strip()}')


def empty_bucket(aws, bucket):
    """Delete every file in the bucket. A bucket that is already gone counts as empty."""
    print(f'\nEmptying s3://{bucket} ...')
    result = aws.run(['s3', 'rm', f's3://{bucket}', '--recursive', '--only-show-errors'], check=False)
    if result.returncode != 0:
        if 'NoSuchBucket' in result.stderr:
            print('The bucket no longer exists; nothing to empty.')
            return
        fail(f'Could not empty the bucket s3://{bucket}:\n{result.stderr.strip()}')
    left = aws.run(['s3api', 'list-objects-v2', '--bucket', bucket, '--max-items', '1',
                    '--query', 'length(Contents || `[]`)', '--output', 'text'], check=False)
    if left.returncode == 0 and left.stdout.strip() not in ('0', ''):
        fail(f'The bucket still has files after emptying it (is versioning on?): s3://{bucket}')
    print('Bucket is empty.')


class Aws:
    def __init__(self, region, profile):
        self.base = ['--region', region] + (['--profile', profile] if profile else [])

    def run(self, args, check=True):
        result = subprocess.run(['aws', *args, *self.base], capture_output=True, text=True)
        if check and result.returncode != 0:
            fail(f'`aws {" ".join(args)}` failed:\n{(result.stderr or result.stdout).strip()}')
        return result


def main():
    script_dir = Path(__file__).resolve().parent
    config = read_samconfig(script_dir)
    parser = argparse.ArgumentParser(description="Empty the app's S3 buckets, then delete the stack.")
    parser.add_argument('--stack-name', default=config.get('stack_name'))
    parser.add_argument('--region', default=config.get('region'))
    parser.add_argument('--profile', default=None, help='AWS profile to use')
    parser.add_argument('--yes', '-y', action='store_true', help="don't ask for confirmation")
    args = parser.parse_args()

    if not args.stack_name or not args.region:
        fail('Could not find the stack name or region in samconfig.toml. Pass --stack-name and --region.')
    for tool in ('aws', 'sam'):
        if not shutil.which(tool):
            fail(f'`{tool}` is not installed or not on PATH.')
    aws = Aws(args.region, args.profile)

    account = aws.run(['sts', 'get-caller-identity', '--query', 'Account', '--output', 'text']).stdout.strip()

    # 1. Find the buckets in the stack outputs.
    query = ('Stacks[0].[StackStatus, '
             + ', '.join(f"Outputs[?OutputKey=='{key}'].OutputValue | [0]" for key, _ in BUCKET_OUTPUTS) + ']')
    result = aws.run(['cloudformation', 'describe-stacks', '--stack-name', args.stack_name,
                      '--query', query, '--output', 'text'], check=False)
    if result.returncode != 0:
        if 'does not exist' in result.stderr:
            fail(f'The stack "{args.stack_name}" was not found in {args.region} (account {account}).')
        fail(f'Could not read stack "{args.stack_name}":\n{result.stderr.strip()}')
    status, *values = result.stdout.strip().split('\t')
    buckets = []   # (output key, what it holds, bucket name or '' when the stack has no such output)
    for (key, what), bucket in zip(BUCKET_OUTPUTS, values + [''] * len(BUCKET_OUTPUTS)):
        bucket = '' if bucket in ('None', 'null') else bucket
        if bucket and not BUCKET_RE.match(bucket):
            fail(f'The {key} output "{bucket}" is not a valid bucket name; refusing to continue.')
        buckets.append((key, what, bucket))

    repos, repo_note = find_s3_repos(script_dir)
    s3_repos = []   # (repo, aws client for its account, number of files in it)
    for repo in repos:
        repo_aws = Aws(args.region, args.profile or repo['profile'])
        s3_repos.append((repo, repo_aws, count_objects(repo_aws, repo['bucket'], repo['prefix'])))

    print(f'Account:  {account}')
    print(f'Region:   {args.region}')
    print(f'Stack:    {args.stack_name}  ({status})')
    for key, what, bucket in buckets:
        print(f'Bucket:   {bucket or f"(no {key} in the stack outputs)"}  ({what})')
    for repo, _, count in s3_repos:
        print(f"S3 repo:  s3://{repo['bucket']}/{repo['prefix']}/  ({count} files)")
    if repo_note:
        print(f'Note:     {repo_note}')
    print()
    print('This permanently deletes the stack and everything in it: the frontend files, the files')
    print('users uploaded, the API, the DynamoDB tables and ALL the data in them. A dev box for this')
    print('app, if you launched one, is not part of this stack; terminate it from the Dev Box page first.')
    if s3_repos:
        print('The S3 repo listed above is deleted too, after the stack. Your local git repository stays.')
    if not args.yes:
        answer = input(f'\nType the stack name ({args.stack_name}) to continue: ').strip()
        if answer != args.stack_name:
            fail('Cancelled.')

    # 2. Empty the buckets.
    for key, what, bucket in buckets:
        if bucket:
            empty_bucket(aws, bucket)
        else:
            print(f'\nNo {key} in the stack outputs; skipping the {what} bucket.')

    # 3. Delete the stack.
    print(f'\nRunning: sam delete --stack-name {args.stack_name} --region {args.region}')
    sam = ['sam', 'delete', '--stack-name', args.stack_name, '--region', args.region, '--no-prompts']
    if args.profile:
        sam += ['--profile', args.profile]
    code = subprocess.run(sam, cwd=script_dir).returncode
    if code != 0:
        fail('`sam delete` failed. The buckets are already empty, so you can run this script again.')
    print(f'\nDeleted {args.stack_name}.')

    # 4. Delete the repo from S3, last, so nothing irreversible happens before the stack is gone.
    for repo, repo_aws, count in s3_repos:
        uri = f"s3://{repo['bucket']}/{repo['prefix']}/"
        print(f'\nDeleting the S3 repo {uri} ...')
        result = repo_aws.run(['s3', 'rm', uri, '--recursive', '--only-show-errors'], check=False)
        if result.returncode != 0:
            fail(f'The stack is deleted, but the S3 repo could not be removed:\n{result.stderr.strip()}')
        if count_objects(repo_aws, repo['bucket'], repo['prefix']):
            fail(f'The stack is deleted, but files remain under {uri} (is versioning on?)')
        print('Deleted.')


if __name__ == '__main__':
    main()
