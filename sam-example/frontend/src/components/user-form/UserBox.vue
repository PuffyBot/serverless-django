<template>
  <div class="box user-box">
    <div v-if="mode == 'signIn'">
      <h1 class="title is-5">Welcome</h1>
      <h2 class="subtitle is-6 mt-2">
        Please sign in to access your account.
      </h2>

      <div class="field">
        <label class="label">Email</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" placeholder="Email" v-model="email">
          <span class="icon is-small is-left">
            <i class="fas fa-envelope"></i>
          </span>
        </div>
      </div>

      <div class="field">
        <label class="label">Password</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" type="password" placeholder="Password" v-model="password" @keyup.enter="signin">
          <span class="icon is-small is-left">
            <i class="fas fa-key"></i>
          </span>
        </div>
      </div>

      <div class="columns mt-5">
        <div class="column is-narrow">
          <div class="field is-grouped">
            <div class="control">
              <button class="button is-link" :disabled="!signInFormValid" :class="{'is-loading': waiting}" @click="signin">Sign in</button>
            </div>
          </div>
        </div>
        <div class="column">
          <div class="field is-grouped is-grouped-right">
            <div class="control">
              <button class="button is-link is-light" @click="mode='forgetPassword'">Forget password</button>
            </div>
            <div class="control" v-if="allowSignUp">
              <button class="button is-link is-light" @click="mode='signUp'">Sign up</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="mode == 'signUp'">
      <h1 class="title is-5">Sign up</h1>
      <h2 class="subtitle is-6 mt-2">
        Please fill in your email to sign up a new user.
      </h2>

      <div class="field">
        <label class="label">Email</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" placeholder="Email" v-model="email">
          <span class="icon is-small is-left">
            <i class="fas fa-envelope"></i>
          </span>
        </div>
        <p class="help is-info">System will send you an email to finish the sign up process.</p>
      </div>

      <div class="columns mt-5">
        <div class="column is-narrow">
          <div class="field is-grouped">
            <div class="control">
              <button class="button is-link" :disabled="!emailValid" :class="{'is-loading': waiting}" @click="signUp">Sign up</button>
            </div>
          </div>
        </div>
        <div class="column">
          <div class="field is-grouped is-grouped-right">
            <div class="control">
              <button class="button is-link is-light" @click="mode='signIn'">Back to sign-in page</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="mode == 'forgetPassword'">
      <h1 class="title is-5">Forget password</h1>
      <h2 class="subtitle is-6 mt-2">
        Please fill in your email to receive reset password link.
      </h2>

      <div class="field">
        <label class="label">Email</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" placeholder="Email" v-model="email">
          <span class="icon is-small is-left">
            <i class="fas fa-envelope"></i>
          </span>
        </div>
      </div>

      <div class="columns mt-5">
        <div class="column is-narrow">
          <div class="field is-grouped">
            <div class="control">
              <button class="button is-link" :disabled="!emailValid" :class="{'is-loading': waiting}" @click="resetPassword">Send reset password link</button>
            </div>
          </div>
        </div>
        <div class="column">
          <div class="field is-grouped is-grouped-right">
            <div class="control">
              <button class="button is-link is-light" @click="mode='signIn'">Back to sign-in page</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="mode == 'resetPassword'">
      <h1 class="title is-5">Reset password</h1>
      <h2 class="subtitle is-6 mt-2">
        Please input your password and submit
      </h2>

      <div class="field my-disbaled-field">
        <label class="label">Email</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input my-disbaled-field" placeholder="Email" readonly disabled :value="email">
          <span class="icon is-small is-left">
            <i class="fas fa-envelope"></i>
          </span>
        </div>
      </div>

      <div class="field">
        <label class="label">New password</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" :class="{'is-danger': newPassword.length < 8}" type="password" placeholder="Password" v-model="newPassword">
          <span class="icon is-small is-left">
            <i class="fas fa-key"></i>
          </span>
        </div>
      </div>

      <div class="field">
        <label class="label">New password again</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" :class="{'is-danger': newPassword != newPasswordAgain}" type="password" placeholder="Password" v-model="newPasswordAgain">
          <span class="icon is-small is-left">
            <i class="fas fa-key"></i>
          </span>
        </div>
      </div>

      <div class="columns mt-5">
        <div class="column is-narrow">
          <div class="field is-grouped">
            <div class="control">
              <button class="button is-link" :disabled="!newPasswordValid" :class="{'is-loading': waiting}" @click="setNewPassword">Submit</button>
            </div>
          </div>
        </div>
        <div class="column">
          <div class="field is-grouped is-grouped-right">
            <div class="control">
              <router-link class="button is-link is-light" :to="'/'">Back to sign-in page</router-link >
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="success" class="notification is-success is-light mt-4">
      <button class="delete" @click="success=''"></button>
      {{success}}
    </div>

    <div v-if="error" class="notification is-danger is-light mt-4">
      <button class="delete" @click="error=''"></button>
      {{error}}
    </div>
  </div>
</template>

<script>
import Vue from 'vue'

export default {
  name: 'user-box',
  components: {
  },
  data () {
    return {
      error: '',
      success: '',
      waiting: false,
      email: '',
      password: '',
      mode: 'signIn', // signIn, signUp, forgetPassword, resetPassword,
      resetPasswordKey: '',
      newPassword: '',
      newPasswordAgain: '',
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    allowSignUp () {
      return this.$store.state.config.allowSignUp
    },
    emailValid () {
      var re = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/
      return re.test(this.email.trim().toLowerCase())
    },
    signInFormValid () {
      return this.emailValid && this.password
    },
    isResetPasswordPage () {
      return this.$route.path == '/user/reset-password'
    },
    newPasswordValid () {
      return this.newPassword.length >= 8 && this.newPassword == this.newPasswordAgain
    },
  },
  watch: {
    mode: function (val) {
      this.error = ''
      this.success = ''
    },
  },
  methods: {
    signin () {
      if (this.waiting || !this.signInFormValid) {
        return
      }
      this.waiting = true
      this.email = this.email.trim().toLowerCase()
      var message = {email: this.email, password: this.password}
      this.$http.post(this.server + '/api/user/auth-user/', message).then(resp => {
        if (resp.body) {
          var user = resp.body
          Vue.http.headers.common['Authorization'] = user.token
          this.$store.commit('user/setUser', user)
          this.email = ''
          this.password = ''
          this.error = ''
        } else {
          this.error = 'Failed to sign in!'
          this.$store.commit('user/reset')
        }
        this.waiting = false
      }, err => {
        this.error = err.body || 'Failed to sign in!'
        this.waiting = false
      })
    },
    resetPassword () {
      if (this.waiting || !this.emailValid) {
        return
      }
      this.waiting = true
      this.error = ''
      this.success = ''
      // Lowercase as signin does, so the link goes to the same account the user signs in to.
      this.email = this.email.trim().toLowerCase()
      var message = {email: this.email}
      this.$http.post(this.server + '/api/user/forget-password', message).then(resp => {
        // The backend answers the same whether or not the email has an account, so say it the same way.
        this.success = 'If ' + this.email + ' has an account, a reset password link has been sent to it. ' +
          'Please check your inbox (and spam folder).'
        this.waiting = false
      }, err => {
        // Errors come back as {err: message}
        this.error = (err.body && err.body.err) || 'Failed to send the reset password link!'
        this.waiting = false
      })
    },
    setNewPassword () {
      if (this.waiting || !this.emailValid || !this.resetPasswordKey || !this.newPasswordValid) {
        return
      }
      this.waiting = true
      this.error = ''
      this.success = ''
      var message = {email: this.email, key: this.resetPasswordKey, password: this.newPassword}
      this.$http.post(this.server + '/api/user/reset-password', message).then(resp => {
        this.newPassword = ''
        this.newPasswordAgain = ''
        this.resetPasswordKey = ''
        this.password = ''
        this.waiting = false
        // after the mode watcher has cleared the messages
        this.$nextTick(() => {
          this.success = 'Your password has been set. Please sign in with your new password.'
        })
      }, err => {
        // Errors come back as {err: message}, e.g. when the link has expired or was already used
        this.error = (err.body && err.body.err) || 'Failed to set the new password! The link may have expired.'
        this.waiting = false
      })
    },
    signUp () {
      if (this.waiting || !this.emailValid || !this.allowSignUp) {
        return
      }
      this.waiting = true
      this.error = ''
      this.success = ''
      // Lowercase as signin does, so the account is the one the user signs in to.
      this.email = this.email.trim().toLowerCase()
      this.$http.post(this.server + '/api/user/sign-up', {email: this.email}).then(resp => {
        // The backend answers the same for a new email and one that already has an account (it then sends a
        // reset-password link), so say it the same way.
        this.success = 'Please check your email (' + this.email + ', and the spam folder) for a link to set ' +
          'your password and finish signing up.'
        this.waiting = false
      }, err => {
        // Errors come back as {err: message}, e.g. 403 when sign-up has been closed
        this.error = (err.body && err.body.err) || 'Failed to sign up!'
        this.waiting = false
      })
    },
  },
  mounted () {
    this.$nextTick(() => {
      if (this.isResetPasswordPage) {
        this.mode = 'resetPassword'
        var urlParams = new URLSearchParams(window.location.search)
        // || '': a link missing a parameter gives null, and emailValid would fail on null.trim()
        this.email = urlParams.get('email') || ''
        this.resetPasswordKey = urlParams.get('key') || ''
      }
    })
    if (this.token) {
      Vue.http.headers.common['Authorization'] = this.token
      this.verifyToken()
    }
  }
}
</script>

<style scoped>
.user-box {
  max-width: 600px;
  margin: 0 auto;
}

</style>
