from ..my_http import MyError, user_required, admin_required
from ..models.app_model import AppModel, APP_STATUSES

@user_required
def check_name_availability(req):
    # Use AppModel's name index to query the name
    # If any one's status is not Deleted, return {'available': False}
    # otherwise, return {'available': True}
    body = req.body if isinstance(req.body, dict) else {}
    name = body.get('appName')
    if not isinstance(name, str) or not name:
        raise MyError('appName is required', 400)

    start_key = None
    while True:
        result = AppModel.query('nameGSI', name, start_key=start_key)
        for app in result['items']:
            if app.status != 'Deleted':
                return {'available': False}
        start_key = result.get('lastKey')
        if not start_key:
            return {'available': True}

@admin_required
def get_active_apps(req):
    apps_data = []
    start_key = None
    while True:
        result = AppModel.query('statusGSI', 'Ready', start_key=start_key)
        for app in result['items']:
            apps_data.append(app.data)
        start_key = result.get('lastKey')
        if not start_key:
            break
    return apps_data
