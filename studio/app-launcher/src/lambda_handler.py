import os
import time
import boto3
import requests

APP_DOMAIN = os.environ['APP_DOMAIN'].rstrip('/')
ADMIN_EMAIL = os.environ['ADMIN_EMAIL']
ADMIN_PASSWORD = os.environ['ADMIN_PASSWORD']

IDLE_SECONDS = 30 * 60
REQUEST_TIMEOUT = 30


def _post(path, token=None, json=None):
    headers = {'Authorization': token} if token else {}
    resp = requests.post(APP_DOMAIN + path, json=json or {}, headers=headers, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def _get(path, token):
    resp = requests.get(APP_DOMAIN + path, headers={'Authorization': token}, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def handle(event, context):
    # call /api/user/auth-user with ADMIN_EMAIL and ADMIN_PASSWORD to get token
    # put token in Authorization to make following calls
    token = _post('/Prod/api/user/auth-user', json={'email': ADMIN_EMAIL, 'password': ADMIN_PASSWORD})['token']

    # call /api/app/get-active-apps to get all active apps
    apps = _get('/Prod/api/app/get-active-apps', token)

    stopped, failed = [], []
    now = time.time()
    # for each app:
    for app in apps:
        app_id = app.get('id')
        sub_id = app.get('subscriptionId')
        if not app_id or not sub_id:
            continue
        try:
            # use app['subscriptionId'] to call /api/subscription/get-sub-app/:sub_id
            sub_app = _get('/Prod/api/subscription/get-sub-app/' + sub_id, token)
            # Only a box that is up can be stopped (the stop API rejects any other status).
            if (sub_app.get('devBox') or {}).get('status') != 'Ready':
                continue
            # if app['devBoxStatus'] and app['devBoxStatus']['lastActivity'] has been half hour ago:
            # lastActivity is Unix seconds, or None when the box has no activity logged yet.
            last_activity = (sub_app.get('devBoxStatus') or {}).get('lastActivity')
            if not last_activity or now - float(last_activity) < IDLE_SECONDS:
                continue
            # call /api/subscription/stop-sub-app-dev-box/:sub_id/:app_id to tigger the state machine
            _post('/Prod/api/subscription/stop-sub-app-dev-box/' + sub_id + '/' + app_id, token)
            stopped.append(app_id)
            print('Stopped idle dev box of app ' + app_id)
        except Exception as e:
            # One app's failure should not keep the others from being checked.
            failed.append(app_id)
            print('Failed to check or stop dev box of app ' + app_id + ': ' + str(e))

    return {'checked': len(apps), 'stopped': stopped, 'failed': failed}
