<template>
  <div>
    <div v-if="isNew">
      <div v-for="(f, i) in newFields" :key="'new-field-'+i">
        <div v-if="f.type == 'bool' && !f.modifiers.includes('auto')">
          <checkbox-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="(f.type == 'int' || f.type == 'float') && !f.modifiers.includes('auto')">
          <number-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'timestamp' && !f.modifiers.includes('auto')">
          <number-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'enum' && !f.modifiers.includes('auto')">
          <string-field :name="f.name" :label="f.name" :value="newUser[f.name]" :options="f.modifiers[0]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'str' && !f.modifiers.includes('auto')">
          <string-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            :required="f.modifiers.includes('required')" @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'text' && !f.modifiers.includes('auto')">
          <textarea-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            :readonly="f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'list' && !f.modifiers.includes('auto')">
          <strings-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'obj' && !f.modifiers.includes('auto')">
          <json-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'email' && !f.modifiers.includes('auto')">
          <string-field :name="f.name" :label="f.name" :value="newUser[f.name]"
            :constraints="emailConstraints" @value-changed="onValueChanged" />
        </div>
      </div>

      <div class="field is-grouped mt-6">
        <div class="control">
          <button class="button is-link" :disabled="!newUserValid" :class="{'is-loading': waitingCreate}" @click="createUser(false)">
            <i class="fas fa-save"></i>&nbsp;&nbsp;
            <span>Create</span>
          </button>
        </div>

        <div class="control">
          <button class="button is-success" :disabled="!newUserValid" :class="{'is-loading': waitingCreate}" @click="createUser(true)">
            <i class="fas fa-user"></i>&nbsp;&nbsp;
            <span>Create & Send invite email</span>
          </button>
        </div>
      </div>

      <article class="message is-success mt-5" v-if="createSucceeded">
        <div class="message-body">
          Created user successfully.
        </div>
      </article>

      <article class="message is-warning mt-5" v-if="inviteWarning">
        <div class="message-body">
          {{inviteWarning}}
          You can send the invite again from
          <router-link :to="'/admin/item/user/' + createdUserId">the user's page</router-link>.
        </div>
      </article>

    </div>
    <div v-else>

      <div v-for="(f, i) in fields" :key="'field-'+i">
        <div v-if="f.type == 'bool'">
          <checkbox-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 || f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'int' || f.type == 'float'">
          <number-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 ||f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'timestamp'">
          <div v-if="i == 0 ||f.modifiers.includes('readonly') || f.modifiers.includes('auto')">
            <string-field :name="f.name" :label="f.name" :readonly="true"
              :tag="(f.name == 'tokenUsedAt' && !localUser.tokenUsedAt) ? {type: 'is-warning', text: 'Not Signed In yet'} : null"
              :value="timestampToDatetime(localUser[f.name])" />
          </div>
          <div v-else>
            <number-field :name="f.name" :label="f.name"
              :value="localUser[f.name]" @value-changed="onValueChanged" />
          </div>
        </div>
        <div v-if="f.type == 'enum'">
          <string-field :name="f.name" :label="f.name" :value="localUser[f.name]" :options="f.modifiers[0]"
            :readonly="i == 0 || f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'str'">
          <string-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 ||f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            :required="f.modifiers.includes('required')" @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'text'">
          <textarea-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 ||f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'list'">
          <strings-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 ||f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'obj'">
          <json-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :tag="(f.name == 'resetPassword' && localUser.passwordLinkTag) ? localUser.passwordLinkTag : null"
            :readonly="i == 0 || f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'email'">
          <string-field :name="f.name" :label="f.name" :value="localUser[f.name]"
            :readonly="i == 0 || f.modifiers.includes('readonly') || f.modifiers.includes('auto')"
            :constraints="emailConstraints" @value-changed="onValueChanged" />
        </div>
        <div v-if="f.type == 'password' && !f.modifiers.includes('readonly') && !f.modifiers.includes('auto')">
          <div class="mt-4">
            <div class="field">
              <label class="label">
                <span>Password</span>
              </label>
              <div class="field">
                <div class="control">
                  <button class="button" @click="changePasswordModal.opened = true">Change password</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="field is-grouped mt-6">
        <div class="control" v-if="!localUser.tokenUsedAt">
          <button class="button is-success" :disabled="Boolean(sentResult)" :class="{'is-loading': waitingSend}" @click="sendInvite">
            <i class="fas fa-user"></i>&nbsp;&nbsp;
            <span>Send invite</span>
          </button>
        </div>
        <div class="control">
          <button class="button is-link" :disabled="!changes.length || !localUserValid" :class="{'is-loading': waitingUpdate}" @click="updateUser">
            <i class="fas fa-save"></i>&nbsp;&nbsp;
            <span>Save</span>
          </button>
        </div>
        <div class="control">
          <button class="button" :disabled="!changes.length" @click="resetUser">Reset</button>
        </div>
        <div class="control">
          <button class="button is-danger is-outlined" :disabled="Boolean(changes.length)" @click="deleteUser">
            <span class="icon">
              <i class="far fa-trash-alt"></i>
            </span>
            <span>Delete</span>
          </button>
        </div>
      </div>

      <div v-if="sentResult" class="notification is-info is-light">
        <button class="delete" @click="sentResult=''"></button>
        {{sentResult}}
      </div>

      <change-password-modal :opened="changePasswordModal.opened" @closeChangePasswordModal="changePasswordModal.opened = false" />

      <article class="message is-warning mt-5" v-if="changes.length && !isNew">
        <div class="message-body">
          You have unsaved changes.
        </div>
      </article>
      
      <article class="message is-success mt-5" v-if="updateSucceeded">
        <div class="message-body">
          Updated user successfully.
        </div>
      </article>

      <article class="message is-success mt-5" v-if="deleteSucceeded">
        <div class="message-body">
          Deleted user successfully.
        </div>
      </article>
    </div>

    <div v-if="error" class="notification is-danger is-light">
      <button class="delete" @click="error=''"></button>
      {{error}}
    </div>

  </div>
</template>

<script>
import dateFormat from 'dateformat'
import StringField from '../form/StringField.vue'
import StringsField from '../form/StringsField.vue'
import NumberField from '../form/NumberField.vue'
import JsonField from '../form/JsonField.vue'
import TextareaField from '../form/TextareaField.vue'
import CheckboxField from '../form/CheckboxField.vue'
import ChangePasswordModal from '../modals/ChangePasswordModal.vue'
import NewPasswordField from '../form/NewPasswordField.vue'

export default {
  name: 'user-table-item',
  components: {
    StringField,
    StringsField,
    CheckboxField,
    NumberField,
    JsonField,
    TextareaField,
    ChangePasswordModal,
    NewPasswordField,
  },
  props: ['table', 'fields', 'item', 'localItem'],
  data () {
    return {
      error: '',
      waitingTable: false,
      waitingItem: false,
      waitingSend: false,
      sentResult: '',
      waitingUpdate: false,
      waitingCreate: false,
      waitingDelete: false,
      newUser: {},
      localUser: {},
      createSucceeded: false,
      inviteWarning: '',
      createdUserId: '',
      deleteSucceeded: false,
      updateSucceeded: false,
      changePasswordModal: {
        opened: false,
      },
      emailConstraints: [{
        match: /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/
      }]
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    adminPrefix () {
      return this.$store.state.config.adminPrefix
    },
    token () {
      return this.$store.state.user.token
    },
    itemId () {
      return this.$route.params.itemId
    },
    isNew () {
      return this.itemId == 'new'
    },
    newFields () {
      var names = ['email', 'username', 'isAdmin', 'groups']
      var fields = []
      for (var name of names) {
        var field = this.fields.find(f => f.name == name)
        if (field) {
          fields.push(field)
        }
      }
      return fields
    },
    newUserValid () {
      var emailRe = this.emailConstraints[0].match
      return emailRe.test(this.newUser.email)
        && this.newUser.username
    },
    changes () {
      var changes = []
      for (var f of this.fields) {
        if (f.modifiers.includes('readonly') || f.modifiers.includes('hidden') || f.modifiers.includes('auto')) {
          continue
        }
        if (JSON.stringify(this.item[f.name]) != JSON.stringify(this.localUser[f.name])) {
          changes.push({name: f.name, value: this.localUser[f.name]})
        }
      }
      if (changes.length) {
        this.updateSucceeded = false
      }
      return changes
    },
    localUserValid () {
      for (var f of this.fields) {
        if (this.isNew && f.type == 'password' && !this.localUser.password) {
          return false
        }
        if (f.type == 'email' && !this.localUser[f.name]) {
          return false
        }
        if (f.type == 'str' && f.modifiers.includes('required') && !this.localUser[f.name]) {
          return false
        }
      }
      return true
    },
  },
  watch: {
    item: function (val) {
      if (val) {
        this.localUser = this.makeLocalUser(val)
      }
    },
  },
  methods: {
    makeLocalUser(item) {
      var localUser = {...item}
      if (!localUser.tokenUsedAt) {
        localUser.notSignedIn = true
      }
      localUser.passwordLink = ''
      localUser.passwordLinkStatus = 'None'
      if (localUser.resetPassword && localUser.resetPassword.key && localUser.resetPassword.expiresAt) {
        var now = Date.now() / 1000
        if (now > localUser.resetPassword.expiresAt) {
          localUser.passwordLinkStatus = 'Expired'
        } else {
          localUser.passwordLinkStatus = 'Active'
          var domain = window.location.hostname
          localUser.passwordLink = 'https://' + domain + '/user/reset-password?email=' + encodeURIComponent(localUser.email) + '&key=' + localUser.resetPassword.key
        }
      }
      localUser.passwordLinkTag = null
      if (localUser.notSignedIn) {
        localUser.passwordLinkTag = localUser.passwordLinkStatus == 'Active' ?
          {type: '', text: localUser.passwordLink} :
          {type: 'is-warning', text: 'Link: ' + localUser.passwordLinkStatus}
      }
      console.log('localUser', localUser)
      return localUser
    },
    timestampToDatetime (t) {
      if (!t) {
        return ''
      }
      var dt = new Date(t * 1000)
      var format = 'yyyy-mm-dd HH:MM:ss'
      return dateFormat(dt, format)
    },
    onValueChanged (val) {
      var name = val[0]
      var value = JSON.parse(JSON.stringify(val[1]))
      if (typeof value === "string") {
        value = value.trim()
      }
      this.newUser[name] = value
      this.localUser[name] = value
    },
    createUser (invite) {
      if (!this.newUserValid || this.waitingCreate) {
        return
      }
      this.waitingCreate = true
      this.error = ''
      this.inviteWarning = ''
      var message = {...this.newUser}
      var url = invite ? (this.server + '/api/user/create-and-invite-user') : (this.server + '/api/user/create-user')
      this.$http.post(url, message).then(resp => {
        var item = resp.body
        var itemId = item[this.table.fields[0][0]]
        this.waitingCreate = false
        if (invite && !item.invited) {
          // The user exists, but did not get the email: stay here so the admin sees it.
          this.createdUserId = itemId
          this.inviteWarning = 'The user was created, but the invite email was not sent: ' +
            (item.inviteError || 'an email was sent to this user too recently.')
          return
        }
        this.createSucceeded = true
        var vm = this
        setTimeout(() => {
          vm.$router.replace('/admin/item/user/' + itemId)
        }, 1000)
      }, err => {
        // Errors come back as {err: message}, e.g. 409 when the email already has a user
        this.error = (err.body && err.body.err) || 'Failed to create the user!'
        this.waitingCreate = false
      })
    },
    sendInvite () {
      if (this.sentResult || this.waitingSend) {
        return
      }
      this.waitingSend = true
      this.error = ''
      this.sentResult = ''
      this.$http.post(this.server + '/api/user/send-invite', {id: this.itemId}).then(resp => {
        this.waitingSend = false
        if (resp.body && resp.body.invited) {
          this.sentResult = 'Invite email sent to ' + this.localUser.email + '. The link works for 3 days.'
        } else {
          this.error = (resp.body && resp.body.error) || 'The invite email was not sent.'
        }
      }, err => {
        // Errors come back as {err: message}
        this.error = (err.body && err.body.err) || 'Failed to send the invite!'
        this.waitingSend = false
      })
    },
    updateUser () {
      if (!this.changes.length) {
        return
      }
      this.waitingUpdate = true
      var message = {}
      for (var c of this.changes) {
        message[c.name] = c.value
      }
      this.$http.post(this.server + this.adminPrefix + 'user/update-item/' + this.itemId, message).then(resp => {
        this.$emit('user-updated')
        this.waitingUpdate = false
        this.updateSucceeded = true
      }, err => {
        this.error = (err.body && err.body.err) || 'Failed to update the user!'
        this.waitingUpdate = false
      })
    },
    resetUser () {
      if (this.changes.length) {
        this.localUser = JSON.parse(JSON.stringify(this.item))
      }
    },
    deleteUser () {
      if (this.changes.length) {
        return
      }
      var confirm = {
        title: 'Delete user',
        message: 'Are you sure to delete this user: ' + this.localUser.email + '?',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.deleteUserConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    deleteUserConfirmed () {
      this.waitingDelete = true
      var message = {}
      this.$http.post(this.server + this.adminPrefix + 'user/delete-item/' + this.itemId, message).then(resp => {
        this.waitingDelete = false
        this.deleteSucceeded = true
        var vm = this
        setTimeout(() => {
          vm.$router.replace('/admin/table/user')
        }, 1000)
      }, err => {
        this.error = (err.body && err.body.err) || 'Failed to delete the user!'
        this.waitingDelete = false
      })
    },
    closeChangePasswordModal () {
      this.changePasswordModal.opened = false
    },
  },
  mounted () {
    if (this.isNew) {
      this.newUser = {
        email: '',
        username: '',
        isAdmin: false,
        groups: [],
      }
    } else {
      if (this.item) {
        this.localUser = this.makeLocalUser(this.item)
      } else {
        this.localUser = {}
      }
    }
  },
}
</script>

<style scoped>

</style>
