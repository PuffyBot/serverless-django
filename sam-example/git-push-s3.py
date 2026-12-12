#!/usr/bin/env python3
"""Push this project to the dev box git bucket (an S3 git remote).

1. Finds the git bucket: the name you pass with --git-bucket-name, or else the GitBucketName output of
   the dev-box-launcher CloudFormation stack (so the launcher must be deployed in that case).
2. If this script lives in a git repo, uses that repo (its root folder name is the repo name).
   Otherwise it creates a repo in this folder (branch `main`, first commit "init repo").
3. Adds (or updates) a remote called `s3` pointing at s3://<git-bucket>/<repo-name> and pushes.
   With --zip the remote uses s3+zip:// instead, and every push also uploads a repo.zip archive next to
   the usual bundle (useful as an AWS CodePipeline S3 source; the dev box does not need it).

The dev box clones from the same location (git clone s3://<git-bucket>/<repo-name>).

Needs: git, git-remote-s3 (pip install git-remote-s3) and AWS credentials with access to the bucket.
The AWS CLI is only needed when the bucket name is looked up from the launcher stack.

Usage: ./git-push-s3.py [--git-bucket-name NAME] [--zip] [--stack-name NAME] [--region REGION]
                        [--profile PROFILE] [--yes]
  --stack-name and --region are only used for the stack lookup, so they are ignored with --git-bucket-name.
  Without --zip, an `s3` remote that was set up with --zip is changed back to s3://.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REMOTE = 's3'
OUTPUT_KEY = 'GitBucketName'
BUCKET_NAME = re.compile(r'^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$')  # S3 bucket naming rules
REPO_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')  # the dev box accepts only plain folder names


def fail(message):
    print(f'Error: {message}', file=sys.stderr)
    sys.exit(1)


def run(argv, cwd=None, env=None, check=True):
    """Run a command without a shell. Returns the CompletedProcess; exits with a message on failure if check."""
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True)
    if check and result.returncode != 0:
        fail(f'`{" ".join(argv)}` failed:\n{(result.stderr or result.stdout).strip()}')
    return result


def git(args, cwd, env=None, check=True):
    return run(['git', *args], cwd=cwd, env=env, check=check)


def find_git_bucket(stack_name, region, profile):
    argv = ['aws', 'cloudformation', 'describe-stacks', '--stack-name', stack_name, '--region', region,
            '--query', f"Stacks[0].Outputs[?OutputKey=='{OUTPUT_KEY}'].OutputValue", '--output', 'text']
    if profile:
        argv += ['--profile', profile]
    result = run(argv, check=False)
    if result.returncode != 0:
        if 'does not exist' in result.stderr:
            fail(f'The stack "{stack_name}" was not found in {region}. '
                 f'Deploy dev-box-launcher first (cd dev-box-launcher && sam build && sam deploy).')
        fail(f'Could not read stack "{stack_name}":\n{result.stderr.strip()}')
    bucket = result.stdout.strip()
    if not bucket or bucket == 'None':
        fail(f'Stack "{stack_name}" has no {OUTPUT_KEY} output. '
             f'Redeploy dev-box-launcher with the latest template (it creates the git bucket).')
    return bucket


def confirm(question, assume_yes):
    if assume_yes:
        return
    if input(f'{question} [y/N] ').strip().lower() not in ('y', 'yes'):
        fail('Cancelled.')


def init_repo(folder, assume_yes):
    """Create a repo in `folder` on branch main with everything committed."""
    print(f'{folder} is not inside a git repository.')
    if not (folder / '.gitignore').exists():
        print('Warning: there is no .gitignore here, so build output and dependencies would be committed.')
    confirm(f'Create a git repo in {folder} and commit all files in it?', assume_yes)
    if git(['init', '-b', 'main'], folder, check=False).returncode != 0:  # git older than 2.28
        git(['init'], folder)
        git(['checkout', '-b', 'main'], folder)
    git(['add', '.'], folder)
    commit = git(['commit', '-m', 'init repo'], folder, check=False)
    if commit.returncode != 0:
        fail('git commit failed (is user.name / user.email set?):\n' + (commit.stderr or commit.stdout).strip())
    print('Created the repo and committed the files on branch main.')
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--git-bucket-name', default=None, metavar='NAME',
                        help='S3 bucket to push to. Without it, the name is read from the launcher stack outputs')
    parser.add_argument('--zip', action='store_true',
                        help='use an s3+zip:// remote, so each push also uploads a repo.zip archive')
    parser.add_argument('--stack-name', default='dev-box-launcher')
    parser.add_argument('--region', default=os.environ.get('AWS_REGION') or 'us-west-2')
    parser.add_argument('--profile', default=None, help='AWS profile for the CloudFormation lookup and the push')
    parser.add_argument('--yes', '-y', action='store_true', help="don't ask before creating a repo")
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    tools = ['git'] if args.git_bucket_name else ['git', 'aws']   # the AWS CLI is only for the stack lookup
    for tool in tools:
        if not shutil.which(tool):
            fail(f'`{tool}` is not installed or not on PATH.')
    scheme = 's3+zip' if args.zip else 's3'
    helper = f'git-remote-{scheme}'   # git runs the program named after the URL scheme
    if not shutil.which(helper):
        fail(f'{helper} is not installed, so git cannot talk to {scheme}:// remotes. '
             'Install it with: pip install git-remote-s3')

    if args.git_bucket_name:
        bucket = args.git_bucket_name.strip()
        if not BUCKET_NAME.match(bucket):
            fail(f'"{bucket}" is not a valid S3 bucket name (3 to 63 lowercase letters, digits, "." and "-").')
    else:
        bucket = find_git_bucket(args.stack_name, args.region, args.profile)

    inside = git(['rev-parse', '--show-toplevel'], script_dir, check=False)
    root = Path(inside.stdout.strip()) if inside.returncode == 0 else init_repo(script_dir, args.yes)

    repo_name = root.name
    if not REPO_NAME.match(repo_name):
        fail(f'The folder name "{repo_name}" has characters the dev box does not accept '
             f'(use letters, digits, ".", "_" and "-").')
    url = f'{scheme}://{bucket}/{repo_name}'

    branch = git(['rev-parse', '--abbrev-ref', 'HEAD'], root, check=False).stdout.strip()
    if not branch or branch == 'HEAD':
        fail('No branch is checked out (detached HEAD, or the repo has no commits yet). '
             'Check out a branch that has a commit and run this again.')

    # Remote: add it, or point an existing `s3` remote at the current bucket.
    current = git(['remote', 'get-url', REMOTE], root, check=False)
    if current.returncode != 0:
        git(['remote', 'add', REMOTE, url], root)
        print(f'Added remote {REMOTE} -> {url}')
    elif current.stdout.strip() != url:
        print(f'Remote {REMOTE} pointed at {current.stdout.strip()}; changing it to {url}')
        git(['remote', 'set-url', REMOTE, url], root)
    else:
        print(f'Remote {REMOTE} already points at {url}')

    # Make the branch track s3 only when it tracks nothing yet. A branch that already tracks something
    # else (for example origin on GitHub) keeps it.
    has_upstream = git(['rev-parse', '--abbrev-ref', f'{branch}@{{upstream}}'], root, check=False).returncode == 0
    push = ['push'] + ([] if has_upstream else ['--set-upstream']) + [REMOTE, branch]
    env = dict(os.environ, **({'AWS_PROFILE': args.profile} if args.profile else {}), GIT_TERMINAL_PROMPT='0')
    print(f'Running: git {" ".join(push)}')
    result = subprocess.run(['git', *push], cwd=root, env=env)
    if result.returncode != 0:
        fail('git push failed.')
    print(f'Done. Pushed {branch} to {url}')


if __name__ == '__main__':
    main()
