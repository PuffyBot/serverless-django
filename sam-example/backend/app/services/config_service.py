"""The app's settings, kept as SSM parameters named PREFIX + NAME, such as /sam-example/APP_URL.

template.yaml creates them (they are not Lambda environment variables because APP_URL needs the CloudFront
distribution, which depends on the function, and S3_FILES_BUCKET's !Ref would be circular too). They can be
read and changed in the console (Systems Manager > Parameter Store) or with `aws ssm get-parameter` /
`put-parameter --overwrite`; a value changed by hand stays until a deploy changes it in the template.

Values are cached for CACHE_SECONDS in each Lambda instance, so a change shows within that time.
An environment variable of the same name overrides the parameter (for example with sam local --env-vars)."""
import logging
import os
import time
import boto3
from ..errors import MyError

PREFIX = '/sam-example/'   # create-app.py sets the app's name here; the template uses /<stack name>/
REGION = 'us-west-2'       # create-app.py sets the app's region here; also used by s3_service and ses_service
NAMES = ['S3_FILES_BUCKET', 'APP_URL', 'OPEN_SIGN_UP', 'EMAIL_SOURCE']   # at most 10 (one GetParameters call)
CACHE_SECONDS = 300

_cache = {'values': None, 'loadedAt': 0.0}


def get(name, default=None):
    """The setting `name` (one of NAMES), or `default` when it is not set."""
    if os.environ.get(name):
        return os.environ[name]
    return _load().get(name, default)


def _load():
    now = time.time()
    if _cache['values'] is not None and now - _cache['loadedAt'] < CACHE_SECONDS:
        return _cache['values']
    try:
        client = boto3.client('ssm', region_name=REGION)
        resp = client.get_parameters(Names=[PREFIX + name for name in NAMES])
    except Exception as e:
        logging.error('Cannot read the app settings from SSM: %s', e)
        if _cache['values'] is not None:   # keep using the last values rather than fail every request
            return _cache['values']
        raise MyError('Cannot read the app settings', 500)
    if resp.get('InvalidParameters'):
        logging.warning('SSM parameters not found: %s', ', '.join(resp['InvalidParameters']))
    _cache['values'] = {p['Name'][len(PREFIX):]: p['Value'] for p in resp.get('Parameters', [])}
    _cache['loadedAt'] = now
    return _cache['values']
