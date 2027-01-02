<template>
  <div class="container my-page-body">
    <div v-if="token" class="p-3">
      <nav class="breadcrumb" aria-label="breadcrumbs">
        <ul>
          <li>
            <router-link :to="'/'" aria-current="page">Subscriptions</router-link>
          </li>
          <li class="is-active">
            <a href="#" aria-current="page">{{ this.subscription ? this.subscription.name :  this.subscriptionId }}</a>
          </li>
        </ul>
      </nav>

      <div class="mt-5">
        <div v-if="waiting">
          <span class="icon is-medium is-size-4">
            <i class="fas fa-spinner fa-pulse"></i>
          </span>
        </div>

        <div v-if="error" class="notification is-danger is-light">
          <button class="delete" @click="error=''"></button>
          {{error}}
        </div>

        <div v-if="!waiting && subscription">
          <div class="mb-6">
            <h5 class="title is-5">Subscription info</h5>

            <div class="field">
              <label class="label">Name</label>
              <div class="control">
                <div class="field has-addons">
                  <div class="control">
                    <input class="input" type="text" v-model="newName">
                  </div>
                  <div class="control">
                    <button class="button" :class="{'is-loading': updating}" :disabled="!newNameValid" @click="updateName">
                      <span class="icon is-small">
                        <i class="fas fa-share"></i>
                      </span>
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <div class="field">
              <label class="label">Status</label>
              <div class="control">
                <span class="tag is-medium" :class="{'is-success': subscription.status == 'Active'}">
                  {{ subscription.status }}
                </span>
              </div>
            </div>

            <div class="field">
              <label class="label">Period</label>
              <div class="control">
                <input class="input is-static" type="text" :value="subscription.periodLabel" readonly />
              </div>
            </div>

          </div>

          <hr v-if="subscription.status != 'Expired'" />

          <div class="mb-6" v-if="subscription.status != 'Expired'">
            <h5 class="title is-5">
              <span>App</span>
              <span class="ml-3" v-if="app">{{app.name}}</span>
              <button class="button is-danger is-light ml-3 del-app-btn" v-if="app && app.status == 'Ready'" @click="deleteApp">
                <span>Delete</span>
                <span class="icon is-small">
                  <i class="fas fa-times"></i>
                </span>
              </button>
            </h5>

            <div v-if="loading">
              <span class="icon is-medium is-size-4">
                <i class="fas fa-spinner fa-pulse"></i>
              </span>
            </div>

            <div class="columns" v-else>
              <div class="column">
                <div class="field" v-if="!app">
                  <div class="control">
                    <button class="button is-link" @click="launchApp">
                      Launch App
                    </button>
                  </div>
                </div>

                <div class="field" v-if="app">
                  <label class="label">Status</label>
                  <div class="control">
                    <span class="tag is-medium" :class="{'is-success': app.status == 'Ready'}">
                      <span>{{ app.status || 'None' }}</span>
                      <span v-if="app.status == 'Initializing' && app.devBox && app.devBox.status">{{ ': ' + app.devBox.status.toLowerCase() }}</span>
                    </span>
                    <span class="icon status-spinner" v-if="refreshing">
                      <i class="fas fa-spinner fa-pulse"></i>
                    </span>
                  </div>
                  <p class="help is-info" v-if="app && (app.status == 'Creating' || app.status == 'Initializing')">
                    It might take several minutes to have your app ready ...
                  </p>
                </div>

                <div class="field" v-if="app && app.status == 'Ready' && app.url">
                  <label class="label">Url</label>
                  <div class="control">
                    <a class="app-url" :href="app.url" target="_blank">
                      <span>{{app.url}}</span>&nbsp;
                      <span class="icon is-small">
                        <i class="fas fa-external-link-alt"></i>
                      </span>
                    </a>
                  </div>
                </div>

                <div class="field" v-if="app && app.status == 'Ready' && app.initPassword">
                  <label class="label">Admin</label>
                  <div class="field is-grouped">
                    <p class="control is-expanded">
                      <input class="input is-static admin-email" readonly type="email" :value="email">
                    </p>
                    <p class="control has-icons-left">
                      <input class="input is-static" readonly :type="showInitPassword ? 'text' : 'password'" :value="app.initPassword">
                      <span class="icon is-small is-left is-clickable" @click="showInitPassword = !showInitPassword">
                        <i class="fas fa-key"></i>
                      </span>
                    </p>
                  </div>
                </div>

                <div class="field" v-if="app && app.status == 'Ready'">
                  <label class="label">Repo</label>
                  <div class="control">
                    <button v-if="!repoUrl" class="button" :class="{'is-loading': gettingRepoUrl}" @click="downloadRepo">
                      <span class="icon is-small">
                        <i class="fas fa-download"></i>
                      </span>
                      <span>Download</span>
                    </button>
                    <a v-if="repoUrl" class="app-url" :href="repoUrl">
                      Download url
                    </a>
                  </div>
                  <p class="help is-warning">
                    Uncommitted changes are not included.
                  </p>
                </div>
              </div>

              <div class="column" v-if="app && app.status == 'Ready' && app.devBox">
                <div class="field">
                  <label class="label">Dev box</label>
                  <div class="control">
                    <span class="tag is-medium" :class="{'is-success': app.devBox.status == 'Ready'}">
                      {{ app.devBox.status || 'None' }}
                    </span>
                    <span class="icon status-spinner" v-if="refreshing">
                      <i class="fas fa-spinner fa-pulse"></i>
                    </span>
                  </div>
                </div>

                <div class="field" v-if="app.devBox.status == 'Ready' && app.devBox.url">
                  <label class="label">Url</label>
                  <div class="control">
                    <a class="app-url" :href="app.devBox.url" target="_blank">
                      <span>{{app.devBox.url}}</span>&nbsp;
                      <span class="icon is-small">
                        <i class="fas fa-external-link-alt"></i>
                      </span>
                    </a>
                  </div>
                </div>

                <div class="field" v-if="app.devBox.status == 'Ready' && app.devBox.instanceId">
                  <label class="label">EC2 Instance</label>
                  <div class="control">
                    <input class="input is-static" readyonly type="text" :value="app.devBox.instanceId">
                  </div>
                </div>

                <div class="field is-grouped">
                  <div class="control" v-if="app.devBox.status == 'Terminated'">
                    <button class="button is-link is-light" @click="startDevBox">
                      <span class="icon is-small">
                        <i class="fas fa-play"></i>
                      </span>
                      <span>Start dev box</span>
                    </button>
                  </div>
                  <div class="control" v-if="app.devBox.status == 'Ready'">
                    <button class="button is-danger is-light" @click="stopDevBox">
                      <span class="icon is-small">
                        <i class="fas fa-trash-alt"></i>
                      </span>
                      <span>Stop dev box</span>
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <article class="message is-info mt-5">
              <div class="message-body">
                Contact <a href="mailto:support@bee-archi.com">support@bee-archi.com</a> for more info or operations like custom domain, sending emails etc.
              </div>
            </article>

          </div>

          <hr />

          <div>
            <h5 class="title is-5">Payments</h5>

            <form :action="server + '/api/stripe/create-checkout-session'" method="POST">
              <input type="hidden" name="subscriptionId" :value="subscription.id">
              <input type="hidden" name="token" :value="token">
              <div class="field">
                <label class="label">Add months</label>
                <div class="control">
                  <div class="field has-addons">
                    <p class="control">
                      <span class="select">
                        <select name="months" v-model="months">
                          <option :value="1">1 month</option>
                          <option :value="2">2 month</option>
                          <option :value="3">3 month</option>
                        </select>
                      </span>
                    </p>
                    <p class="control">
                      <a class="button is-static">
                        {{ priceLabel }}
                      </a>
                    </p>
                    <p class="control">
                      <button class="button is-link" type="submit">
                        Pay
                      </button>
                    </p>
                  </div>
                </div>
              </div>
            </form>

            <div class="mt-5" v-if="payments">
              <label class="label">Payments history</label>
              <div class="control">
                <table class="table is-hoverable is-striped">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th class="has-text-centered">Date</th>
                      <th class="has-text-right">Paid amount</th>
                      <th class="has-text-right">Months</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(payment, index) in payments" :key="'p-' + index">
                      <td>{{ index + 1 }}</td>
                      <td class="has-text-centered">{{ new Date(payment.updatedAt * 1000).toLocaleDateString('en-US') }}</td>
                      <td class="has-text-right">{{ '$' + payment.paymentAmount.toFixed(2) }}</td>
                      <td class="has-text-right">{{ payment.months }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

          </div>

          <create-app-modal :opened="createAppModel.opened" :subscriptionId="createAppModel.subscriptionId" @closeCreateAppModal="closeCreateAppModal" />
          
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import Vue from 'vue'
import CreateAppModal from '../components/modals/CreateAppModal.vue'

export default {
  name: 'subscription',
  components: {
    CreateAppModal
  },
  data () {
    return {
      waiting: false,
      loading: false,
      error: '',
      subscription: null,
      newName: '',
      updating: false,
      months: 1,
      payments: null,
      app: null,
      interval: null,
      refreshing: false,
      showInitPassword: false,
      createAppModel: {
        opened: false,
        subscriptionId: null,
      },
      repoUrl: null,
      gettingRepoUrl: false,
    }
  },
  computed: {
    token () {
      return this.$store.state.user.token
    },
    email () {
      return this.$store.state.user.email
    },
    subscriptionId () {
      return this.$route.params.subscriptionId
    },
    server () {
      return this.$store.state.config.server
    },
    unitPrice () {
      return this.$store.state.config.unitPrice
    },
    newNameValid () {
      if (!this.subscription) {
        return false
      }
      return (this.newName != this.subscription.name) && this.newName.trim()
    },
    priceLabel () {
      if (!this.subscription) {
        return ''
      }
      var total = this.unitPrice * this.months
      return '$' + total.toFixed(2)
    }
  },
  methods: {
    getSunscription () {
      this.waiting = true
      this.error = ''
      this.$http.get(this.server + '/api/subscription/get-subscription/' + this.subscriptionId).then(resp => {
        this.buildSubscription(resp.body)
        if (this.subscription != 'Expired' && this.subscription.appId) {
          this.getSubscriptionApp()
        }
        this.waiting = false
      }, (err) => {
        this.error = err.body
        this.waiting = false
      })
    },
    buildSubscription (data) {
      var sub = {...data}
      sub.months = 1
      sub.price = this.unitPrice
      sub.priceLabel = '$' + sub.price.toFixed(2)
      if (sub.startTime) {
        var startDate = new Date(sub.startTime * 1000)
        var endDate = new Date(sub.endTime * 1000)
        sub.periodLabel = startDate.toLocaleDateString('en-US') + ' ~ ' + endDate.toLocaleDateString('en-US')
      }
      this.subscription = sub
      this.newName = sub.name
    },
    updateName () {
      if (!this.newNameValid) {
        return
      }
      this.updating = true
      this.$http.post(this.server + '/api/subscription/update-sub-name/' + this.subscriptionId, {name: this.newName.trim()}).then(resp => {
        this.subscription.name = this.newName.trim()
      }).catch(err => {
        this.error = err.body
      }).finally(() => {
        this.updating = false
      })
    },
    getPayments() {
      this.$http.get(this.server + '/api/subscription/get-sub-payments/' + this.subscriptionId).then(resp => {
        this.payments = resp.body.map(this.buildPayment).sort((a, b) => b.createTime - a.createTime)
      })
    },
    buildPayment (data) {
      var payment = {...data}
      return payment
    },
    getSubscriptionApp (subId) {
      var subId = this.subscriptionId
      this.refreshing = true
      if (!this.app) {
        this.loading = true
      }
      this.$http.get(this.server + '/api/subscription/get-sub-app/' + subId).then(resp => {
        var app = resp.body
        if (app.status == 'Creating' || app.status == 'Initializing') {
          if (!this.interval) {
            this.waitForAppStatus('Ready')
          }
        } else if (app.status == 'Deleting') {
          if (!this.interval) {
            this.waitForAppStatus('Deleted')
          }
        }
        if (app.status == 'Deleted') {
          this.app = null
          this.subscription.appId = null
        } else {
          this.app = app
        }
        this.refreshing = false
        this.loading = false
      }).catch(err => {
        this.app = null
        this.subscription.appId = null
        this.refreshing = false
        this.loading = false
      })
    },
    waitForAppStatus (status, devBox) {
      if (this.interval) {
        return
      }
      var vm = this
      this.interval = setInterval(() => {
        var app = vm.app
        if (app) {
          var targetStatuses = [status, 'Failed']
          var thisStatus = devBox ? app.devBox.status : app.status
          if (targetStatuses.includes(thisStatus)) {
            clearInterval(vm.interval)
            vm.interval = null
          } else {
            vm.getSubscriptionApp()
          }
        } else {
          if (status == 'Deleted' && !devBox) {
            clearInterval(vm.interval)
            vm.interval = null
          } else {
            vm.getSubscriptionApp()
          }
        }
      }, 5000)
    },
    launchApp () {
      this.createAppModel = {
        opened: true,
        subscriptionId: this.subscriptionId,
      }
    },
    closeCreateAppModal (appId) {
      if (appId) {
        var subId = this.subscriptionId
        this.waitForAppStatus('Ready')
      }
      this.createAppModel = {
        opened: false,
        subscriptionId: null,
      }
    },
    waitForAppStarted (subId) {
      if (this.intervalMap[subId]) {
        return
      }
      var vm = this
      var newInterval = setInterval(() => {
        var app = vm.subAppMap[subId]
        if (app && (app.status == 'Ready' || app.status == 'Failed')) {
          var interval = vm.intervalMap[subId]
          clearInterval(interval)
          vm.intervalMap[subId] = null
        } else {
          vm.getSubscriptionApp(subId)
        }
      }, 5000);
      Vue.set(this.intervalMap, subId, newInterval)
    },
    deleteApp () {
      var confirm = {
        title: 'Delete app',
        message: 'Are you sure to delete this app "' + this.app.name + '"? This will delete all the resources of the app. And this action CANNOT be undone.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.deleteAppConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    deleteAppConfirmed () {
      this.app.status = 'Deleting'
      var subId = this.app.subscriptionId
      var appId = this.app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/delete-subscription-app/' + subId + '/' + appId, message).then(resp => {
        this.waitForAppStatus('Deleted')
      }).catch(err => {
        this.error = err.body
      })
    },
    startDevBox () {
      var confirm = {
        title: 'Start dev box',
        message: 'Are you sure to start this dev box? This may take a couple of minute for the dev box ready.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.startDevBoxConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    startDevBoxConfirmed () {
      var subId = this.app.subscriptionId
      var appId = this.app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/start-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        this.app = resp.body
        this.waitForAppStatus('Ready', true)
      }).catch(err => {
        this.error = err.body
      })
    },
    stopDevBox () {
      var confirm = {
        title: 'Stop dev box',
        message: 'Are you sure to stop this dev box? The dev box can be restarted later, but uncommitted changes currently on this dev box will be gone. ',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.stopDevBoxConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    stopDevBoxConfirmed () {
      var subId = this.app.subscriptionId
      var appId = this.app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/stop-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        this.app = resp.body
        this.waitForAppStatus('Terminated', true)
      }).catch(err => {
        this.error = err.body
      })
    },
    downloadRepo () {
      var subId = this.app.subscriptionId
      this.gettingRepoUrl = true
      this.$http.get(this.server + '/api/subscription/get-sub-app-repo-url/' + subId).then(resp => {
        this.repoUrl = resp.body.repoUrl
        this.gettingRepoUrl = false
      }).catch(err => {
        this.gettingRepoUrl = false
      })
    },
  },
  mounted () {
    if (this.token) {
      Vue.http.headers.common['Authorization'] = this.token
      this.getSunscription()
      this.getPayments()
    } else {
      this.$router.push('/')
    }
  }
}
</script>

<style scoped>
.admin-email {
  text-overflow: ellipsis;
}
.del-app-btn {
  position: relative;
  top: -6px;
}
</style>
