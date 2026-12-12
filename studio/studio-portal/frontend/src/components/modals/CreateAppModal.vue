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
              <input class="input" type="text" placeholder="app name" v-model="appName">
            </p>
            <div class="control">
              <button class="button is-info">
                Check availbility
              </button>
            </div>
          </div>
          <p class="help is-info app-name-help">App name must only contain lowercase letters and numbers with length >= 3</p>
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
          <a class="button is-link" :disabled="!appNameValid" :class="{'is-loading': waiting}" @click="createApp">Create</a>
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
      appName: '',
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
    appNameValid () {
      return true
    },
  },
  methods: {
    close(){
      this.$emit('closeCreateAppModal', false)
    },
    createApp () {
      var message = {appName: 'sam-' + this.appName}
      this.waiting = true
      this.$http.post(this.server + '/api/subscription/create-subscription-app/' + this.subscriptionId, message).then(resp => {
        
        this.waiting = false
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
