import time
import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

context_cache = {}

def get_resource(role=None, region='us-east-1'):
    cache_key = str(role) + '__' +region
    if cache_key in context_cache:
        return context_cache[cache_key]
    if role:
        sts_connection = boto3.client('sts')
        acct_b = sts_connection.assume_role(RoleArn=role, RoleSessionName='cross_acct_lambda')

        ACCESS_KEY = acct_b['Credentials']['AccessKeyId']
        SECRET_KEY = acct_b['Credentials']['SecretAccessKey']
        SESSION_TOKEN = acct_b['Credentials']['SessionToken']

        resource = boto3.resource(
            'dynamodb',
            aws_access_key_id=ACCESS_KEY,
            aws_secret_access_key=SECRET_KEY,
            aws_session_token=SESSION_TOKEN,
            region_name=region
        )
    else:
        resource = boto3.resource('dynamodb', region_name=region)
    context_cache[cache_key] = resource
    return resource


def create_table(table_name, attribute_definitions, key_schema, global_secondary_indexes=[], role=None, region='us-east-1'):
    resource = get_resource(role, region)
    if len(global_secondary_indexes):
        table = resource.create_table(
            TableName=table_name,
            AttributeDefinitions=attribute_definitions,
            KeySchema=key_schema,
            GlobalSecondaryIndexes=global_secondary_indexes,
            BillingMode='PAY_PER_REQUEST'
        )
    else:
        table = resource.create_table(
            TableName=table_name,
            AttributeDefinitions=attribute_definitions,
            KeySchema=key_schema,
            BillingMode='PAY_PER_REQUEST'
        )
    return table


def get_table(table_name, role=None, region='us-east-1'):
    cache_key = str(role) + '__' + region + '__' + table_name
    if cache_key in context_cache:
        return context_cache[cache_key]
    resource = get_resource(role, region)
    table = resource.Table(table_name)
    context_cache[cache_key] = table
    return table

def get_item(table, key_name, key_value):
    response = table.get_item(Key={ key_name: key_value })
    return response.get('Item', None)

def update_item(table, key_name, key_value, attr_updates):
    key = { key_name: key_value }
    exp_names = {}
    exp_values = {}
    exp_parts = []
    for attr_name in attr_updates:
        exp_names['#' + attr_name] = attr_name
        exp_values[':' + attr_name] = attr_updates[attr_name]
        exp_parts.append('#' + attr_name + ' = :' + attr_name)
        
    exp = 'SET '  + ', '.join(exp_parts)
    table.update_item(
        Key=key,
        ExpressionAttributeNames=exp_names,
        ExpressionAttributeValues=exp_values,
        UpdateExpression=exp,
    )

def increment_attr(table, key_name, key_value, attr):
    response = table.update_item(
        Key={key_name: key_value},
        ExpressionAttributeNames={'#' + attr: attr},
        ExpressionAttributeValues={':inc': 1},
        UpdateExpression='ADD #' + attr + ' :inc',
        ReturnValues='UPDATED_NEW'
    )
    return response['Attributes'][attr]

def append_list_attr(table, key_name, key_value, attr, item):
    """Atomically append item to the list attribute and return the updated list.

    If the attribute is missing or null, it is set to [item]. If it exists
    but is not a list, a TypeError is raised.
    """
    key = {key_name: key_value}
    names = {'#a': attr}

    # Missing or list: append (creating the list when missing).
    try:
        response = table.update_item(
            Key=key,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues={':item': [item], ':empty': [], ':list': 'L'},
            UpdateExpression='SET #a = list_append(if_not_exists(#a, :empty), :item)',
            ConditionExpression='attribute_not_exists(#a) OR attribute_type(#a, :list)',
            ReturnValues='UPDATED_NEW'
        )
        return response['Attributes'][attr]
    except ClientError as e:
        if e.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise

    # Attribute exists and is not a list: null is replaced, anything else is an error.
    try:
        response = table.update_item(
            Key=key,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues={':new': [item], ':null': 'NULL'},
            UpdateExpression='SET #a = :new',
            ConditionExpression='attribute_type(#a, :null)',
            ReturnValues='UPDATED_NEW'
        )
        return response['Attributes'][attr]
    except ClientError as e:
        if e.response['Error']['Code'] != 'ConditionalCheckFailedException':
            raise

    raise TypeError("Attribute '" + attr + "' exists but is not a list")

def create_item(table, item, key_name):
    table.put_item(Item=item, ConditionExpression='attribute_not_exists(' + key_name + ')')

def delete_item(table, key_name, key_value):
    table.delete_item(Key={ key_name: key_value })

def query(table, index_name, index_key, index_value, asc=True, limit=None, start_key=None):
    kwargs = {
        'IndexName': index_name,
        'KeyConditionExpression': Key(index_key).eq(index_value),
        'ScanIndexForward': asc,
    }
    if limit is not None:
        kwargs['Limit'] = limit
    if start_key is not None:
        kwargs['ExclusiveStartKey'] = start_key
    resp = table.query(**kwargs)
    return {
        'items': resp.get('Items', []),
        'lastKey': resp.get('LastEvaluatedKey'),
    }

def scan(table, limit=None, start_key=None):
    kwargs = {}
    if limit is not None:
        kwargs['Limit'] = limit
    if start_key is not None:
        kwargs['ExclusiveStartKey'] = start_key
    resp = table.scan(**kwargs)
    return {
        'items': resp.get('Items', []),
        'lastKey': resp.get('LastEvaluatedKey'),
    }

def batch_get_items(table_name, keys, role=None, region='us-east-1'):
    """Fetch many items by primary key and return them as a list.

    keys is a list of key dicts, e.g. [{'id': 'a'}, {'id': 'b'}]. Duplicate keys
    are fetched once. Missing items are skipped and the result order is not
    guaranteed to match the order of keys.
    """
    resource = get_resource(role, region)

    unique_keys = []
    seen = set()
    for key in keys:
        marker = tuple(sorted(key.items()))
        if marker not in seen:
            seen.add(marker)
            unique_keys.append(key)

    items = []
    # BatchGetItem accepts at most 100 keys per request.
    for i in range(0, len(unique_keys), 100):
        request = {table_name: {'Keys': unique_keys[i:i + 100]}}
        delay = 0.05
        for attempt in range(8):
            response = resource.batch_get_item(RequestItems=request)
            items.extend(response.get('Responses', {}).get(table_name, []))
            request = response.get('UnprocessedKeys')
            if not request:
                break
            # Throttled or response too large: retry the leftover keys with backoff.
            time.sleep(delay)
            delay *= 2
        else:
            raise RuntimeError('batch_get_items: unprocessed keys remain after retries')
    return items
