<template>
  <div class="modal" :class="{'is-active': opened}">
    <div class="modal-background"></div>
    <div class="modal-card">
      <header class="modal-card-head">
        <p class="modal-card-title">Create App </p>
        <button class="delete" @click="close"></button>
      </header>
      <section class="modal-card-body">
        <div class="field">
          <label class="label">App name</label>
          <div class="field has-addons">
            <p class="control">
              <a class="button is-static">
                sam-
              </a>
            </p>
            <p class="control is-expanded">
              <input class="input" :class="{'is-danger': !nameValid}" type="text" placeholder="app name" v-model="name">
            </p>
            <div class="control" v-if="nameAvailable === null || nameAvailable === undefined">
              <button class="button" :disabled="!nameValid" @click="checkAvailability">
                Check availability
              </button>
            </div>
            <p class="control" v-if="nameAvailable === true">
              <a class="button is-static">
                <span class="icon is-small has-text-success">
                  <i class="fas fa-check"></i>
                </span>
              </a>
            </p>
            <p class="control" v-if="nameAvailable === false">
              <a class="button is-static">
                <span class="icon is-small has-text-danger">
                  <i class="fas fa-times"></i>
                </span>
              </a>
            </p>
          </div>
          <p class="help is-info app-name-help">App name must be 3 to 20 characters of a-z, 0-9, and hyphens (-).</p>
        </div>
        
        <div v-if="error" class="notification is-danger is-light mt-5">
          <button class="delete" @click="error=''"></button>
          {{error}}
        </div>
        <div v-if="success" class="notification is-success is-light mt-5">
          <button class="delete" @click="success=''"></button>
          {{success}}
        </div>
      </section>
      <footer class="modal-card-foot">
        <div class="buttons">
          <a class="button is-link" :disabled="!nameValid || nameAvailable === false" :class="{'is-loading': waiting}" @click="createApp">Create</a>
          <a class="button" @click="close">Close</a>
        </div>
      </footer>
    </div>
  </div>
</template>

<script>
export default {
  name: 'create-app-modal',
  props: ['opened', 'subscriptionId'],
  data () {
    return {
      waiting: false,
      error: '',
      success: '',
      name: '',
      nameAvailable: null,
      infoHelp: 'App name must only contain lowercase alphabet characters and numbers with length >= 3'
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    token () {
      return this.$store.state.user.token
    },
    nameValid () {
      return /^[a-z0-9][a-z0-9-]{1,18}[a-z0-9]$/.test(this.name || '')
    },
  },
  watch: {
    name: function (val) {
      this.nameAvailable = null
    },
    opened: function (val) {
      this.err = ''
      this.success = ''
      this.nameAvailable = null
    },
  },
  methods: {
    close(){
      this.$emit('closeCreateAppModal', false)
    },
    checkAvailability () {
      if (!this.nameValid) {
        return
      }
      var message = {appName: 'sam-' + this.name}
      this.waiting = true
      this.$http.post(this.server + '/api/app/check-name-availability', message).then(resp => {
        this.nameAvailable = resp.body.available
        this.waiting = false
      }).catch(err => {
        this.error = err.body
        this.waiting = false
      })
    },
    createApp () {
      if (!this.nameValid || this.nameAvailable === false) {
        return
      }
      var confirm = {
        title: 'Create App',
        message: 'Are you sure to create the app with name "sam-' + this.name + '"? You CANNOT change this name after created.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.createAppConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    createAppConfirmed () {
      var message = {appName: 'sam-' + this.name}
      this.waiting = true
      this.$http.post(this.server + '/api/subscription/create-subscription-app/' + this.subscriptionId, message).then(resp => {
        this.success = 'The app has been created but needs several minutes to set up...'
        var app = resp.body
        setTimeout(() => {
          this.$emit('closeCreateAppModal', app.id)
          this.waiting = false
        }, 3000);
      }).catch(err => {
        this.error = err.body
        this.waiting = false
      })
    },
  },
}
</script>

<style>
.app-name-help {
  position: relative;
  top: -10px;
}
</style>
