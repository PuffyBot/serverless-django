import uuid, time
from ..services import dynamo_service
from ..errors import MyError


class Model:
    GSIs = {}

    def __init__(self, data={}):
        self.set_data(data)

    def set_data(self, data):
        self.data = {}
        for field in self.Fields:
            field_name = field[0]
            value = data.get(field_name, None)
            self.data[field_name] = value
            setattr(self, field_name, value)

    def get_data(self):
        self.data = {}
        for field in self.Fields:
            field_name = field[0]
            value = getattr(self, field_name)
            self.data[field_name] = value
        return self.data

    def save(self):
        if self.id:
            diff = self.get_diff()
            if len(diff):
                model = self.update(self.id, diff)
                self.set_data(model.data)
        else:
            model = self.create(self.get_data())
            self.set_data(model.data)

    def get_diff(self):
        old_data = {**self.data}
        new_data = self.get_data()
        diff = {}
        for f in self.Fields[1:]:
            k = f[0]
            if old_data[k] != new_data[k]:
                diff[k] = new_data[k]
        return diff

    @classmethod
    def get(cls, key_value):
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        item = dynamo_service.get_item(table, key_field, key_value)
        if item:
            return cls(item)
        return None

    @classmethod
    def batch_get(cls, key_values):
        key_field = cls.Fields[0][0]
        keys = [{key_field: v} for v in key_values]
        items = dynamo_service.batch_get_items(cls.TableName, keys)
        return [cls(i) for i in items]

    @classmethod
    def get_by_index(cls, index_name, index_value):
        table = dynamo_service.get_table(cls.TableName)
        index_key = cls.GSIs.get(index_name)
        if index_key is None:
            raise MyError('No such index ' + index_name)
        result = dynamo_service.query(table, index_name, index_key, index_value)
        if not len(result.get('items')):
            return None
        return cls(result.get('items')[0])

    @classmethod
    def query(cls, index_name, index_value, asc=True, limit=None, start_key=None, raw_result=False):
        table = dynamo_service.get_table(cls.TableName)
        index_key = cls.GSIs.get(index_name)
        if index_key is None:
            raise MyError('No such index ' + index_name)
        result = dynamo_service.query(table, index_name, index_key, index_value, asc=asc, limit=limit, start_key=start_key)
        if raw_result:
            return result
        items = [cls(i) for i in result.get('items')]
        return {
            'items': items,
            'lastKey': result.get('lastKey'),
        }

    @classmethod
    def scan(cls, limit=None, start_key=None, raw_result=False):
        table = dynamo_service.get_table(cls.TableName)
        result = dynamo_service.scan(table, limit=limit, start_key=start_key)
        if raw_result:
            return result
        items = [cls(i) for i in result.get('items')]
        return {
            'items': items,
            'lastKey': result.get('lastKey'),
        }

    @classmethod
    def create(cls, data):
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        key_value = data.get(key_field)
        if not key_value:
            data[key_field] = str(uuid.uuid4())
        timestamp = int(time.time())
        for f in cls.Fields[1:]:
            if len(f) < 3:
                continue
            if f[1] == 'timestamp' and (f[2] == 'auto-create' or f[2] == 'auto-update'):
                data[f[0]] = timestamp
        item = cls(data)
        dynamo_service.create_item(table, item.data, key_field)
        return item

    @classmethod
    def update(cls, key_value, updates):
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        data = {}
        timestamp = int(time.time())
        for f in cls.Fields[1:]:
            field_name = f[0]
            if field_name in updates:
                data[field_name] = updates[field_name]
            if len(f) >= 3 and f[1] == 'timestamp' and f[2] == 'auto-update':
                data[f[0]] = timestamp
        dynamo_service.update_item(table, key_field, key_value, data)
        item = dynamo_service.get_item(table, key_field, key_value)
        return cls(item)

    @classmethod
    def increment_field(cls, key_value, field):
        cls.check_field(field, 'int')
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        dynamo_service.increment_attr(table, key_field, key_value, field)
        cls.auto_update_timestamp(key_value)
        item = dynamo_service.get_item(table, key_field, key_value)
        return cls(item)

    @classmethod
    def append_list_field(cls, key_value, field, item):
        cls.check_field(field, 'list')
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        dynamo_service.append_list_attr(table, key_field, key_value, field, item)
        cls.auto_update_timestamp(key_value)
        item = dynamo_service.get_item(table, key_field, key_value)
        return cls(item)

    @classmethod
    def check_field(cls, field_name, field_type=None):
        for f in cls.Fields[1:]:
            if f[0] != field_name:
                continue
            if not field_type:
                return
            if len(f) == 1:
                if field_type == 'obj':
                    return
                raise MyError('Expect ' + field_name + ' of ' + field_type + ', but not defined')
            if field_type == f[1]:
                return
            raise MyError('Expect ' + field_name + ' of ' + field_type )
        raise MyError('No such field ' + field_name)

    @classmethod
    def auto_update_timestamp(cls, key_value):
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        data = {}
        timestamp = int(time.time())
        for f in cls.Fields[1:]:
            field_name = f[0]
            if len(f) >= 3 and f[1] == 'timestamp' and f[2] == 'auto-update':
                data[field_name] = timestamp
        if len(data):
            dynamo_service.update_item(table, key_field, key_value, data)


    @classmethod
    def delete(cls, key_value):
        table = dynamo_service.get_table(cls.TableName)
        key_field = cls.Fields[0][0]
        dynamo_service.delete_item(table, key_field, key_value)
