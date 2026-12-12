import fcntl
import json
import os
import re
import subprocess
import threading
import time
from urllib.parse import quote

from flask import Flask, jsonify, request
import requests

app = Flask(__name__)

SERVICES = {
    'frontendService': 'frontend-dev',
    'backendService': 'backend-dev',
    'codingAgentService': 'coding-agent-ws',
}
REPO_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
SKIP_DIRS = {'node_modules', '.git', 'venv', '.venv', '__pycache__', '.aws-sam', 'dist'}
MAX_SEARCH_DEPTH = 4
BUCKET_NAME = re.compile(r'^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$')
UNIT_DIR = os.path.expanduser('~/.config/systemd/user')
# unit -> the status key whose path becomes its WorkingDirectory
UNIT_WORKDIR_KEY = {
    'coding-agent-ws': 'codingAgentPath',
    'frontend-dev': 'frontendPath',
    'backend-dev': 'samPath',
}
CLONE_TIMEOUT = 540  # run gunicorn with --timeout larger than this, or it kills the request


ENV_FILE = os.path.expanduser('~/.config/dev-box.env')


def get_setting(name):
    """A setting from the environment, or else from ~/.config/dev-box.env. Never from a request."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        with open(ENV_FILE, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line.startswith(name + '='):
                    return line.split('=', 1)[1].strip().strip('"\'')
    except OSError:
        pass
    return ''


def get_prod_api_server():
    return get_setting('PROD_API_SERVER')


def check_token(token):
    """True only if the prod API accepts `token` for this dev box. Fails closed.

    Studio dev box (STUDIO_APP and STUDIO_SUBSCRIPTION both set): the token's user must own the
    subscription and that subscription must have the app, which the studio API's check-sub-app
    endpoint verifies (HTTP 200 means yes).
    Any other dev box: the token must belong to an admin of the prod app."""
    server = get_prod_api_server()
    if not token or not isinstance(token, str) or not server:
        return False
    studio_app = get_setting('STUDIO_APP')
    studio_sub = get_setting('STUDIO_SUBSCRIPTION')
    base = server.rstrip('/')
    try:
        if studio_app and studio_sub:
            # The ids come from this box's own settings, not from the request; quote them anyway.
            resp = requests.post(
                f'{base}/Prod/api/subscription/check-sub-app/{quote(studio_sub, safe="")}/{quote(studio_app, safe="")}',
                json={}, headers={'Authorization': token}, timeout=10)
            return resp.status_code == 200
        if studio_app or studio_sub:
            # Half-configured studio box: do not fall back to the admin check, which is a different rule.
            app.logger.error('STUDIO_APP and STUDIO_SUBSCRIPTION must both be set, or neither')
            return False
        resp = requests.post(
            base + '/Prod/api/user/verify-token',
            json={}, headers={'Authorization': token}, timeout=10)
        if resp.status_code != 200:
            return False
        return resp.json().get('isAdmin') is True
    except (requests.RequestException, ValueError):
        return False


def find_dir(root, name):
    """First directory called `name` under root (shallowest first, alphabetical), or None."""
    root_depth = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, _ in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if dirpath.count(os.sep) - root_depth >= MAX_SEARCH_DEPTH:
            dirnames[:] = []
        if name in dirnames:
            return os.path.join(dirpath, name)
    return None


def service_status(unit):
    """ActiveState of a systemd user unit (active, inactive, failed, ...), or 'not-installed'."""
    env = dict(os.environ)
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    try:
        out = subprocess.run(
            ['systemctl', '--user', 'show', unit, '-p', 'LoadState', '-p', 'ActiveState'],
            capture_output=True, text=True, timeout=10, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return 'unknown'
    props = dict(line.split('=', 1) for line in out.stdout.splitlines() if '=' in line)
    if out.returncode != 0 or 'ActiveState' not in props:
        return 'unknown'
    if props.get('LoadState') == 'not-found':
        return 'not-installed'
    return props['ActiveState']


# Services whose communication counts as the dev box's activity.
ACTIVITY_UNITS = ('backend-dev', 'coding-agent-ws')


def unit_last_log_time(unit):
    """Unix time (whole seconds) of the newest journal entry of a systemd user unit, or None.

    backend-dev (sam local start-api) writes a line for every request it serves, and coding-agent-ws
    writes an "activity: ..." line for every connection, message, tool call and reply."""
    try:
        out = subprocess.run(
            ['journalctl', '--user-unit', unit, '-n', '1', '-o', 'json', '--no-pager', '-q'],
            capture_output=True, text=True, timeout=10, env=systemctl_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = out.stdout.strip().splitlines()
    if out.returncode != 0 or not lines:
        return None
    try:
        return int(json.loads(lines[-1])['__REALTIME_TIMESTAMP']) // 1_000_000   # microseconds
    except (ValueError, KeyError, TypeError):
        return None


def last_activity():
    """The latest of the activity units' last log times, or None if neither has any log."""
    times = [t for t in map(unit_last_log_time, ACTIVITY_UNITS) if t]
    return max(times) if times else None


def valid_repo(repo):
    # `repo` becomes a path under ~, so allow a plain folder name only (no '/', no '..').
    return isinstance(repo, str) and bool(REPO_NAME.match(repo)) and not repo.endswith('..')


def systemctl_env():
    env = dict(os.environ)
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    return env


def run_cmd(argv, env=None, timeout=60):
    """Run a command without a shell; returns (exit_code, combined_output)."""
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                             stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return -1, f'timed out after {timeout}s'
    except OSError as e:
        return -1, str(e)
    return out.returncode, (out.stdout + out.stderr).strip()


def build_status(repo):
    result = {
        'repoPath': None,
        'frontendPath': None,
        'samPath': None,
        'codingAgentPath': None,
        'frontendService': None,
        'backendService': None,
        'codingAgentService': None,
        'lastActivity': None,
    }

    # ~/repo exists?
    repo_path = os.path.join(os.path.expanduser('~'), repo)
    if os.path.isdir(repo_path):
        result['repoPath'] = repo_path

        # frontendPath: first subfolder named "frontend"; samPath: its parent
        frontend_path = find_dir(repo_path, 'frontend')
        if frontend_path:
            result['frontendPath'] = frontend_path
            result['samPath'] = os.path.dirname(frontend_path)

            # codingAgentPath: the coding-agent folder next to frontend
            coding_agent_path = os.path.join(result['samPath'], 'coding-agent')
            if os.path.isdir(coding_agent_path):
                result['codingAgentPath'] = coding_agent_path

    # status of the three user services
    for key, unit in SERVICES.items():
        result[key] = service_status(unit)

    # last time backend-dev or coding-agent-ws did anything (Unix seconds), or None
    result['lastActivity'] = last_activity()
    return result


def set_working_directory(unit, path):
    """Point the unit's WorkingDirectory at `path`. Returns True if the file changed."""
    if '\n' in path or '\r' in path:
        raise ValueError('unsupported characters in path')
    unit_file = os.path.join(UNIT_DIR, unit + '.service')
    with open(unit_file, encoding='utf-8') as f:
        text = f.read()
    line = 'WorkingDirectory=' + path.replace('%', '%%')  # '%' starts a systemd specifier
    if re.search(r'^WorkingDirectory=.*$', text, flags=re.M):
        new = re.sub(r'^WorkingDirectory=.*$', lambda m: line, text, count=1, flags=re.M)
    elif '[Service]' in text:
        new = text.replace('[Service]', '[Service]\n' + line, 1)
    else:
        raise ValueError(f'{unit_file} has no [Service] section')
    if new == text:
        return False
    tmp = unit_file + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(new)
    os.replace(tmp, unit_file)
    return True


@app.route('/dev-box/status', methods=['POST'])
def get_dev_box_status():
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    if not check_token(token):
        return jsonify({'error': 'Cannot verify admin'}), 401

    repo = data.get('repo')
    if not valid_repo(repo):
        return jsonify({'error': 'Invalid repo name'}), 400
    return jsonify(build_status(repo))


class ServiceSetupError(Exception):
    """The services could not be pointed at the repo or started. `details` is command output, if any, and `paths`
    what build_status found."""
    def __init__(self, message, details=None, paths=None):
        super().__init__(message)
        self.details = details
        self.paths = paths or {}


def point_services_at_repo_and_start(repo, messages):
    """Update WorkingDirectory in the three user service files to the folders found in ~/<repo>, reload systemd and
    start the services (a service already running with an old directory is restarted). Used by /dev-box/setup
    after it checks the repo out, and by init-app after it builds the app. Appends what it did to `messages` and
    raises ServiceSetupError if a folder is missing or a file cannot be changed."""
    # find codingAgentPath, frontendPath and samPath
    paths = build_status(repo)
    missing = [k for k in UNIT_WORKDIR_KEY.values() if not paths[k]]
    if missing:
        raise ServiceSetupError('Could not find ' + ', '.join(missing) + ' in the repo', paths=paths)

    # update WorkingDirectory in the three user service files
    changed = set()
    for unit, key in UNIT_WORKDIR_KEY.items():
        try:
            if set_working_directory(unit, paths[key]):
                changed.add(unit)
                messages.append(f'Updated {unit}.service: WorkingDirectory={paths[key]}')
        except (OSError, ValueError) as e:
            raise ServiceSetupError(f'Cannot update {unit}.service: {e}', paths=paths) from None
    env = systemctl_env()
    code, out = run_cmd(['systemctl', '--user', 'daemon-reload'], env=env)
    if code != 0:
        raise ServiceSetupError('daemon-reload failed', details=out, paths=paths)

    # Start the services. A service already running with an old directory is restarted.
    # --no-block: backend-dev runs `sam build` first, which can outlast the HTTP request.
    for verb, units in (('restart', [u for u in UNIT_WORKDIR_KEY if u in changed]),
                        ('start', [u for u in UNIT_WORKDIR_KEY if u not in changed])):
        if not units:
            continue
        code, out = run_cmd(['systemctl', '--user', verb, '--no-block', *units], env=env)
        if code != 0:
            messages.append(f'systemctl --user {verb} {" ".join(units)} failed: {out}')
        else:
            messages.append(f'Requested {verb} of {", ".join(units)}')


@app.route('/dev-box/setup', methods=['POST'])
def setup_dev_box():
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    if not check_token(token):
        return jsonify({'error': 'Cannot verify admin'}), 401

    repo = data.get('repo')
    git_bucket = data.get('gitBucket')
    if not valid_repo(repo):
        return jsonify({'error': 'Invalid repo name'}), 400
    messages = []

    # if ~/repo does not exist, check it out from S3: git clone s3://{git_bucket}/{repo} ~/{repo}
    repo_path = os.path.join(os.path.expanduser('~'), repo)
    if not os.path.isdir(repo_path):
        if not isinstance(git_bucket, str) or not BUCKET_NAME.match(git_bucket):
            return jsonify({'error': 'Invalid gitBucket'}), 400
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
        code, out = run_cmd(['git', 'clone', f's3+zip://{git_bucket}/{repo}', repo_path],
                            env=env, timeout=CLONE_TIMEOUT)
        if code != 0:
            return jsonify({'error': 'git clone failed', 'details': out[-2000:]}), 500
        messages.append(f'Cloned s3://{git_bucket}/{repo} into {repo_path}')
    else:
        messages.append(f'{repo_path} already exists; skipped clone')

    try:
        point_services_at_repo_and_start(repo, messages)
    except ServiceSetupError as e:
        body = {'error': str(e), **e.paths, 'messages': messages}
        if e.details is not None:
            body['details'] = e.details
        return jsonify(body), 500

    # finally return the result like get_dev_box_status
    result = build_status(repo)
    result['messages'] = messages
    return jsonify(result)

# ---------- init-app: build and deploy this studio box's app ----------
INIT_LOCK_FILE = os.path.expanduser('~/.cache/dev-box-init.lock')
INIT_REQUIRED = ('PROD_API_SERVER', 'CODING_AGENT_ORIGINS', 'STUDIO_SUBSCRIPTION', 'STUDIO_APP',
                 'STUDIO_APP_NAME', 'STUDIO_EMAIL', 'INIT_PASSWORD', 'GITHUB_SOURCE', 'S3_BUCKET', 'APP_BOUNDARY')
CREATE_APP_NAME = re.compile(r'^[a-z][a-z0-9]*(-[a-z0-9]+)*$')   # what create-app.py accepts, without "sam-"
BOUNDARY_NAME = re.compile(r'^[A-Za-z0-9+=,.@_-]{1,128}$')       # an IAM policy name, as create-app.py --boundary takes
EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
FRONTEND_URL = re.compile(r'==> Done:\s*(\S+)')                  # printed by deploy-frontend.sh
BUILD_TIMEOUT = 1800
DEPLOY_TIMEOUT = 3600
DELETE_TIMEOUT = 3600   # deleting a CloudFront distribution alone can take a quarter of an hour


class InitError(Exception):
    """A step of init-app failed. The message is safe to log (it never contains secrets)."""


def load_init_config():
    """(settings, None), or (None, a message saying what is wrong). Everything comes from this box's settings."""
    cfg = {name: get_setting(name) for name in INIT_REQUIRED}
    missing = [name for name, value in cfg.items() if not value]
    if missing:
        return None, 'Missing settings: ' + ', '.join(missing)
    problems = []
    if not cfg['GITHUB_SOURCE'].startswith('https://'):
        problems.append('GITHUB_SOURCE must be an https:// URL')
    if not BUCKET_NAME.match(cfg['S3_BUCKET']):
        problems.append('S3_BUCKET is not a valid bucket name')
    name = cfg['STUDIO_APP_NAME']
    # The app folder is ~/<STUDIO_APP_NAME>, which is what /dev-box/status looks for, and create-app.py
    # always makes sam-<name>, so the name has to start with "sam-".
    if not name.startswith('sam-') or not CREATE_APP_NAME.match(name[len('sam-'):]):
        problems.append('STUDIO_APP_NAME must be sam-<lowercase name>, for example sam-studio-first')
    if not EMAIL.match(cfg['STUDIO_EMAIL']):
        problems.append('STUDIO_EMAIL is not a valid email address')
    if not BOUNDARY_NAME.match(cfg['APP_BOUNDARY']):
        problems.append('APP_BOUNDARY is not a valid IAM policy name')
    return (None, '; '.join(problems)) if problems else (cfg, None)


def try_lock_init():
    """Take the init lock (shared by all gunicorn workers). Returns the open lock file, or None if taken."""
    os.makedirs(os.path.dirname(INIT_LOCK_FILE), exist_ok=True)
    handle = open(INIT_LOCK_FILE, 'w')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def get_ec2_region():
    """The region of this EC2 instance, from the instance metadata service (IMDSv2)."""
    base = 'http://169.254.169.254/latest'
    try:
        token = requests.put(base + '/api/token', headers={'X-aws-ec2-metadata-token-ttl-seconds': '60'}, timeout=3)
        token.raise_for_status()
        resp = requests.get(base + '/meta-data/placement/region',
                            headers={'X-aws-ec2-metadata-token': token.text}, timeout=3)
        resp.raise_for_status()
    except requests.RequestException:
        raise InitError('Cannot read this instance\'s region from the metadata service') from None
    return resp.text.strip()


def init_env(region):
    """Environment for the build and deploy commands."""
    env = dict(os.environ)
    env.update({'AWS_REGION': region, 'AWS_DEFAULT_REGION': region, 'SAM_CLI_TELEMETRY': '0'})
    env.pop('INIT_PASSWORD', None)   # only the create-admin step gets it
    # git-push-s3.py makes the first commit of the app's repo, and git refuses to without an identity.
    for key, default in (('name', 'dev-box'), ('email', 'dev-box@example.invalid')):
        if not run_cmd(['git', 'config', '--get', f'user.{key}'], timeout=10)[1].strip():
            env[f'GIT_AUTHOR_{key.upper()}'] = env[f'GIT_COMMITTER_{key.upper()}'] = default
    return env


def run_step(label, argv, cwd, env, timeout, tolerate=None):
    """Run one command; returns its output. On failure the end of the output goes to the log, not to callers.
    If `tolerate` is given and appears in the output of a failed command, that failure is accepted."""
    app.logger.info('init-app: %s', label)
    try:
        out = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise InitError(f'{label}: timed out after {timeout}s') from None
    except OSError as e:
        raise InitError(f'{label}: cannot run {argv[0]} ({e})') from None
    text = (out.stdout or '') + (out.stderr or '')
    if out.returncode != 0 and tolerate and tolerate in text:
        app.logger.info('init-app: %s: already done (%s)', label, tolerate)
        return text
    if out.returncode != 0:
        app.logger.error('init-app: %s failed (exit %s). Last output:\n%s', label, out.returncode, text[-3000:])
        raise InitError(f'{label} failed (exit code {out.returncode})')
    return text


def post_studio(token, cfg, kind, payload):
    """Tell the studio API about progress. kind: 'dev-box' (the box's own status) or 'app'.
    Best effort with a few retries: a failed progress update must not undo the real work."""
    path = {'dev-box': 'update-sub-app-dev-box', 'app': 'update-sub-app'}[kind]
    url = (f"{cfg['PROD_API_SERVER'].rstrip('/')}/Prod/api/subscription/{path}/"
           f"{quote(cfg['STUDIO_SUBSCRIPTION'], safe='')}/{quote(cfg['STUDIO_APP'], safe='')}")
    for attempt in range(3):
        try:
            if requests.post(url, json=payload, headers={'Authorization': token}, timeout=15).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(2)
    app.logger.error('init-app: could not post %s to the studio API (%s)', sorted(payload), path)   # keys only: no password
    return False


def run_init(cfg, token):
    """Create the app from the template, build it, deploy it, add the first admin and push the code."""
    home = os.path.expanduser('~')
    app_folder = cfg['STUDIO_APP_NAME']
    app_dir = os.path.join(home, app_folder)
    clone_dir = os.path.join(home, os.path.basename(cfg['GITHUB_SOURCE'].rstrip('/')).removesuffix('.git'))

    def progress(status):
        post_studio(token, cfg, 'dev-box', {'status': status})

    def failed():
        progress('Failed')
        post_studio(token, cfg, 'app', {'status': 'Failed'})   # so the app does not stay "Creating" forever

    try:
        post_studio(token, cfg, 'app', {'status': 'Initializing'})   # also resets an earlier 'Failed' when this is a retry
        post_studio(token, cfg, 'dev-box', {'url': cfg['CODING_AGENT_ORIGINS'], 'status': 'Creating'})

        region = get_ec2_region()
        env = init_env(region)

        # Get the template and make this app from it. Both steps are skipped when their result already exists,
        # so running init-app again after a failure carries on where it stopped.
        if not os.path.isdir(clone_dir):
            run_step('git clone', ['git', 'clone', '--', cfg['GITHUB_SOURCE']], home, env, 600)
        if not os.path.isdir(app_dir):
            # --boundary puts the app's permissions boundary on every role in its template, so the Lambda can only
            # do what that policy allows. Without a boundary there is no app: the setting is required above.
            run_step('create-app', ['python3', 'create-app.py', app_folder[len('sam-'):], '--region', region,
                                    '--boundary', cfg['APP_BOUNDARY']],
                     clone_dir, env, 600)
        if not os.path.isdir(app_dir):
            raise InitError(f'create-app did not make {app_dir}')

        progress('Building')
        run_step('sam build', ['sam', 'build'], app_dir, env, BUILD_TIMEOUT)

        progress('Deploying backend')
        # No prompts: samconfig.toml asks to confirm the change set, which nobody could answer here.
        run_step('sam deploy', ['sam', 'deploy', '--no-confirm-changeset', '--no-fail-on-empty-changeset'],
                 app_dir, env, DEPLOY_TIMEOUT)

        progress('Deploying frontend')
        out = run_step('deploy-frontend', ['./deploy-frontend.sh'], app_dir, env, BUILD_TIMEOUT)
        match = FRONTEND_URL.search(out)
        if not match:
            raise InitError('deploy-frontend finished without printing the frontend URL')
        frontend_url = match.group(1)

        # First admin user. The password goes in the environment, not on the command line. On a second run
        # the user already exists, which is fine.
        email = cfg['STUDIO_EMAIL']
        admin_env = dict(env, INIT_PASSWORD=cfg['INIT_PASSWORD'])
        run_step('create admin', ['python3', 'create_admin.py', '--email', email, '--username', email.split('@')[0]],
                 os.path.join(app_dir, 'backend'), admin_env, 300, tolerate='already exists')

        run_step('git-push-s3', ['python3', 'git-push-s3.py', '--git-bucket-name', cfg['S3_BUCKET'],
                                 '--zip', '--yes'], app_dir, env, 900)

        # Like /dev-box/setup, without the checkout (the app is already here): point the three services at the
        # app's folders and start them, so the box is ready to develop the app.
        messages = []
        try:
            point_services_at_repo_and_start(app_folder, messages)
        except ServiceSetupError as e:
            raise InitError(f'starting the services failed: {e}') from None
        app.logger.info('init-app: %s', '; '.join(messages))

        progress('Ready')
        # The admin password goes to the studio with the result, so the owner can sign in to the new app.
        post_studio(token, cfg, 'app', {'status': 'Ready', 'url': frontend_url, 'initPassword': cfg['INIT_PASSWORD']})
        app.logger.info('init-app: done, app is at %s', frontend_url)
    except InitError as e:
        app.logger.error('init-app failed: %s', e)
        failed()
    except Exception:   # the thread must never die silently
        app.logger.exception('init-app crashed')
        failed()


def run_init_locked(cfg, token, lock):
    try:
        run_init(cfg, token)
    finally:
        lock.close()   # releases the lock


@app.route('/dev-box/init-app', methods=['POST'])
def init_app():
    """Build the studio app on this box. Body: {token}. Answers 202 at once; the work continues in the
    background and reports progress to the studio API (dev box status Creating, Building, Deploying
    backend, Deploying frontend, Ready, or Failed; the app itself goes Creating, then Ready with its URL, or Failed)."""
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    if not check_token(token):
        return jsonify({'error': 'Cannot verify the user'}), 401
    cfg, problem = load_init_config()
    if problem:
        app.logger.error('init-app: %s', problem)
        return jsonify({'error': 'This dev box is not set up for init-app'}), 500
    lock = try_lock_init()
    if lock is None:
        return jsonify({'error': 'The app is already being initialized'}), 409
    try:
        threading.Thread(target=run_init_locked, args=(cfg, token, lock), daemon=True).start()
    except RuntimeError:
        lock.close()
        return jsonify({'error': 'Cannot start the initialization'}), 500
    return jsonify({'ok': True, 'status': 'Creating'}), 202


# ---------- delete-app: delete this box's app (its stack, and its repo in S3) ----------
def run_delete(repo, git_bucket, token, studio):
    """Delete the app in ~/<repo> with its delete-stack.py. `studio` holds the studio API settings, or is
    None on a box that has no studio app to report to."""
    home = os.path.expanduser('~')
    app_dir = os.path.join(home, repo)

    def app_status(status):
        if studio:
            post_studio(token, studio, 'app', {'status': status})

    try:
        env = init_env(get_ec2_region())
        # The folder may be gone (a fresh box, or one rebuilt from the image): get the code back from S3,
        # because the stack's name and the way to delete it are in there.
        if not os.path.isdir(app_dir):
            if not git_bucket:
                raise InitError(f'{app_dir} does not exist and there is no git bucket to get it from')
            run_step('git clone', ['git', 'clone', '--', f's3://{git_bucket}/{repo}', app_dir],
                     home, env, CLONE_TIMEOUT)
        if not os.path.isfile(os.path.join(app_dir, 'delete-stack.py')):
            raise InitError(f'{app_dir} has no delete-stack.py')

        app_status('Deleting')
        # --yes: nobody can answer the confirmation here. A stack that is already gone counts as deleted.
        run_step('delete-stack', ['python3', 'delete-stack.py', '--yes'], app_dir, env, DELETE_TIMEOUT,
                 tolerate='was not found')
        app_status('Deleted')
        app.logger.info('delete-app: %s deleted', repo)
    except InitError as e:
        app.logger.error('delete-app failed: %s', e)
        app_status('Failed')
    except Exception:   # the thread must never die silently
        app.logger.exception('delete-app crashed')
        app_status('Failed')


def run_delete_locked(repo, git_bucket, token, studio, lock):
    try:
        run_delete(repo, git_bucket, token, studio)
    finally:
        lock.close()


@app.route('/dev-box/delete-app', methods=['POST'])
def delete_app():
    """Delete the app in ~/<repo>. Body: {token, repo, gitBucket}. Answers 202 at once; the work continues in
    the background. On a studio box the app's status goes Deleting, then Deleted (or Failed)."""
    data = request.get_json(silent=True) or {}
    token = data.get('token')
    if not check_token(token):
        return jsonify({'error': 'Cannot verify the user'}), 401
    repo = data.get('repo')
    if not valid_repo(repo):
        return jsonify({'error': 'Invalid repo name'}), 400
    # A studio box only ever deletes its own app.
    studio_app_name = get_setting('STUDIO_APP_NAME')
    if studio_app_name and repo != studio_app_name:
        return jsonify({'error': 'This dev box does not have that app'}), 400
    # The box's own bucket setting wins over the request, so a caller cannot make the box fetch and run code
    # from some other bucket.
    git_bucket = get_setting('S3_BUCKET') or data.get('gitBucket') or ''
    if git_bucket and not BUCKET_NAME.match(git_bucket):
        return jsonify({'error': 'Invalid gitBucket'}), 400

    studio = {name: get_setting(name) for name in ('PROD_API_SERVER', 'STUDIO_SUBSCRIPTION', 'STUDIO_APP')}
    if not all(studio.values()):
        studio = None   # not a studio box: nothing to report to

    lock = try_lock_init()   # the same lock as init-app: never both at once
    if lock is None:
        return jsonify({'error': 'The app is being initialized or deleted already'}), 409
    try:
        threading.Thread(target=run_delete_locked, args=(repo, git_bucket, token, studio, lock),
                         daemon=True).start()
    except RuntimeError:
        lock.close()
        return jsonify({'error': 'Cannot start the deletion'}), 500
    return jsonify({'ok': True, 'status': 'Deleting'}), 202
