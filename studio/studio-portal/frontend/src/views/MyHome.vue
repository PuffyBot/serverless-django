<template>
  <div class="container my-page-body">
    <section class="section" v-if="!token">
      <h1 class="title is-5">Develop your fullstack web app fully on Cloud</h1>
      <h2 class="subtitle is-6 mt-2">
        Tell AI what you want and see the results right away
      </h2>

      <div class="field">
        <label class="label">Email</label>
        <div class="control has-icons-left has-icons-right">
          <input class="input" type="email" placeholder="Email" v-model="loginEmail">
          <span class="icon is-small is-left">
            <i class="fas fa-envelope"></i>
          </span>
        </div>
      </div>

      <div class="field is-grouped mt-5">
        <div class="control">
          <button class="button is-link" :class="{'is-loading': sending}" :disabled="!emailValid" @click="sendLink">Send secure login link to my email</button>
        </div>
      </div>

      <div v-if="error" class="notification is-danger is-light">
        <button class="delete" @click="error=''"></button>
        {{error}}
      </div>

      <div v-if="sent" class="notification is-success is-light">
        <span>The login link has been sent to your email. Please login from there.</span>
        <span v-if="first"><br/>Your 7-day free trial has been added to your account and started.</span>
      </div>
    </section>

    <div v-if="token" class="p-3">
      <nav class="breadcrumb" aria-label="breadcrumbs">
        <ul>
          <li class="is-active"><a href="#" aria-current="page">Subscriptions</a></li>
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

        <div v-if="!waiting">
          <div v-if="subscriptions">
            <div v-if="subscriptions.length">
              <div class="columns is-multiline">
                <div class="column is-half" v-for="sub in subscriptions" :key="'sub-' + sub.id">
                  <div class="card">
                    <header class="card-header" :class="{'is-clickable': sub.status != 'Not started'}" @click="openSubscription(sub)">
                      <p class="card-header-title">{{ sub.name }}</p>
                      <button class="card-header-icon" v-if="sub.status != 'Not started'">
                        <span class="icon">
                          <i class="fas fa-angle-right" aria-hidden="true"></i>
                        </span>
                      </button>
                      <button class="card-header-icon" v-if="sub.status == 'Not started'" @click="deleteSubscription(sub)">
                        <span class="icon">
                          <i class="fas fa-trash" aria-hidden="true"></i>
                        </span>
                      </button>
                    </header>
                    <div class="card-content">
                      <div class="content">
                        <div class="field is-horizontal">
                          <div class="field-label is-normal">
                            <label class="label">Status</label>
                          </div>
                          <div class="field-body">
                            <div class="field">
                              <div class="control">
                                <span class="tag is-medium status-tag" :class="{'is-success': sub.status == 'Active'}">
                                  {{ sub.status }}
                                </span>
                              </div>
                              <p class="help is-info" v-if="sub.status == 'Not started'">
                                Please refresh page later after making payment.
                              </p>
                            </div>
                          </div>
                        </div>

                        <form :action="server + '/api/stripe/create-checkout-session'" method="POST">
                          <input type="hidden" name="subscriptionId" :value="sub.id">
                          <input type="hidden" name="token" :value="token">
                          <div class="field is-horizontal mt-5" v-if="sub.status != 'Active'">
                            <div class="field-label is-normal">
                              <label class="label">Buy</label>
                            </div>
                            <div class="field-body">
                              <div class="field has-addons">
                                <p class="control">
                                  <span class="select">
                                    <select name="months" v-model="sub.months" @change="computePrice(sub)">
                                      <option :value="1">1 month</option>
                                      <option :value="2">2 month</option>
                                      <option :value="3">3 month</option>
                                    </select>
                                  </span>
                                </p>
                                <p class="control">
                                  <a class="button is-static">
                                    {{ sub.priceLabel }}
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

                        <div class="field is-horizontal" v-if="sub.status == 'Active'">
                          <div class="field-label is-normal">
                            <label class="label">Period</label>
                          </div>
                          <div class="field-body">
                            <div class="field">
                              <div class="control static-field-value">
                                <input class="input is-static" type="text" :value="sub.periodLabel" readonly />
                              </div>
                              <p class="help is-info period-help">
                                <span>Open <a @click="openSubscription(sub)">subscription</a> to extend the period.</span>
                              </p>
                            </div>
                          </div>
                        </div>

                        <div class="field is-horizontal" v-if="sub.status == 'Active' && !sub.appId && !subAppMap[sub.id]">
                          <div class="field-label is-normal">
                            <label class="label">App</label>
                          </div>
                          <div class="field-body">
                            <div class="field">
                              <div class="control">
                                <button class="button is-link" :class="{'is-loading': launching}" @click="launchApp(sub)">
                                  Launch App
                                </button>
                              </div>
                            </div>
                          </div>
                        </div>

                        <hr v-if="sub.status != 'Expired' && sub.appId" />

                        <div v-if="sub.status != 'Expired' && sub.appId && !subAppMap[sub.id]">
                          <span class="icon is-medium is-size-4">
                            <i class="fas fa-spinner fa-pulse"></i>
                          </span>
                        </div>

                        <div class="field is-horizontal" v-if="subAppMap[sub.id]">
                          <div class="field-label is-normal">
                            <label class="label">App</label>
                          </div>
                          <div class="field-body">
                            <div class="field" :class="{'is-grouped': subAppMap[sub.id].status == 'Ready'}">
                              <div class="control">
                                <span class="tag is-medium status-tag" :class="{'is-success': subAppMap[sub.id].status == 'Ready'}" v-if="!refreshing">
                                  <span>{{ subAppMap[sub.id].status }}</span>
                                  <span v-if="subAppMap[sub.id].status == 'Initializing' && subAppMap[sub.id].devBox && subAppMap[sub.id].devBox.status">{{ ': ' + subAppMap[sub.id].devBox.status.toLowerCase() }}</span>
                                </span>
                                <span class="icon status-spinner" v-else>
                                  <i class="fas fa-spinner fa-pulse"></i>
                                </span>
                              </div>
                              <p class="control" v-if="subAppMap[sub.id].status == 'Ready'">
                                <button class="button is-danger is-light" @click="deleteApp(subAppMap[sub.id])">
                                  <span>Delete</span>
                                  <span class="icon is-small">
                                    <i class="fas fa-times"></i>
                                  </span>
                                </button>
                              </p>
                              <p class="help is-info" v-if="subAppMap[sub.id].status == 'Creating' || subAppMap[sub.id].status == 'Initializing'">
                                It might take several minutes to have your app ready ...
                              </p>
                            </div>
                          </div>
                        </div>

                        <div class="field is-horizontal" v-if="subAppMap[sub.id] && subAppMap[sub.id].status == 'Ready'">
                          <div class="field-label is-normal">
                            <label class="label">Url</label>
                          </div>
                          <div class="field-body">
                            <div class="field">
                              <div class="control">
                                <a class="app-url" :href="subAppMap[sub.id].url" target="_blank">
                                  <span>{{subAppMap[sub.id].url}}</span>&nbsp;
                                  <span class="icon is-small">
                                    <i class="fas fa-external-link-alt"></i>
                                  </span>
                                </a>
                              </div>
                            </div>
                          </div>
                        </div>

                        <div class="field is-horizontal" v-if="subAppMap[sub.id] && subAppMap[sub.id].status == 'Ready'">
                          <div class="field-label is-normal">
                            <label class="label">Admin</label>
                          </div>
                          <div class="field-body">
                            <div class="field">
                              <p class="control is-expanded">
                                <input class="input is-static admin-email" readonly type="email" placeholder="Email" :value="email">
                              </p>
                            </div>
                            <div class="field">
                              <p class="control is-expanded has-icons-left">
                                <input class="input is-static" readonly :type="showInitPassword ? 'text' : 'password'" :value="subAppMap[sub.id].initPassword">
                                <span class="icon is-small is-left is-clickable" @click="showInitPassword = !showInitPassword">
                                  <i class="fas fa-key"></i>
                                </span>
                              </p>
                            </div>
                          </div>
                        </div>

                        <div class="field is-horizontal" v-if="subAppMap[sub.id] && subAppMap[sub.id].status == 'Ready' && subAppMap[sub.id].devBox">
                          <div class="field-label is-normal">
                            <label class="label">Dev box</label>
                          </div>
                          <div class="field-body" v-if="subAppMap[sub.id].devBox.status == 'Ready'">
                            <div class="field">
                              <div class="control">
                                <a class="app-url" :href="subAppMap[sub.id].devBox.url" target="_blank">
                                  <span>{{subAppMap[sub.id].devBox.url}}</span>&nbsp;
                                  <span class="icon is-small">
                                    <i class="fas fa-external-link-alt"></i>
                                  </span>
                                </a>
                                <a class="has-text-danger del-dev-box" @click="stopDevBox(subAppMap[sub.id])">
                                  <span class="icon is-small">
                                    <i class="fas fa-trash-alt"></i>
                                  </span>
                                </a>
                              </div>
                              <p class="help is-warning dev-box-help">
                                Will be auto destroyed after no activity for half hour.
                              </p>
                            </div>
                          </div>
                          <div class="field-body" v-else>
                            <div class="field">
                              <div class="control">
                                <span class="tag is-medium status-tag">
                                  <span v-if="!refreshing">{{ subAppMap[sub.id].devBox.status }}</span>
                                  <span v-else class="icon status-spinner">
                                    <i class="fas fa-spinner fa-pulse"></i>
                                  </span>
                                </span>
                                <a v-if="subAppMap[sub.id].devBox.status == 'Terminated'" class="has-text-link start-dev-box" @click="startDevBox(subAppMap[sub.id])">
                                  <span class="icon is-small">
                                    <i class="fas fa-play"></i>
                                  </span>
                                </a>
                              </div>
                            </div>
                          </div>
                        </div>

                      </div>
                    </div>
                  </div>
                </div>
              </div>

            </div>
            <div v-else>
              No subscriptions found. Please add subscription and make payment to activate subscription.
            </div>
          </div>

          <div class="buttons mt-6 mb-6">
            <a class="button" :class="{'is-loading': creating}" @click="createSubscription">
              <span class="icon">
                <i class="fas fa-plus"></i>
              </span>
              <span>New subscription</span>
            </a>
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
  name: 'my-home',
  components: {
    CreateAppModal
  },
  data () {
    return {
      error: '',
      waiting: false,
      loginEmail: '',
      sending: false,
      sent: false,
      first: false,
      subscriptions: null,
      creating: false,
      subAppMap: {},
      launching: false,
      intervalMap: {},
      refreshing: false,
      createAppModel: {
        opened: false,
        subscriptionId: null,
      },
      showInitPassword: false,
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    token () {
      return this.$store.state.user.token
    },
    email () {
      return this.$store.state.user.email
    },
    unitPrice () {
      return this.$store.state.config.unitPrice
    },
    emailValid () {
      var re = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/
      return re.test(this.loginEmail.trim().toLowerCase())
    },
  },
  methods: {
    sendLink () {
      var message = {
        email: this.loginEmail.trim().toLowerCase(),
        origin: window.location.origin
      }
      this.sending = true
      this.$http.post(this.server + '/api/user/send-login-link', message).then(resp => {
        this.first = resp.body.first
        this.sent = true
      }).catch(err => {
        this.error = err.body
      }).finally(() => {
        this.sending = false
      })
    },
    createSubscription () {
      this.creating = true
      this.$http.post(this.server + '/api/subscription/create-subscription', {}).then(resp => {
        this.subscriptions.push(this.makeSubscription(resp.body))
      }).catch(err => {
        this.error = err.body
      }).finally(() => {
        this.creating = false
      })
    },
    makeSubscription (data) {
      var sub = {...data}
      sub.months = 1
      sub.price = this.unitPrice
      sub.priceLabel = '$' + sub.price.toFixed(2)
      if (sub.startTime) {
        var startDate = new Date(sub.startTime * 1000)
        var endDate = new Date(sub.endTime * 1000)
        sub.periodLabel = startDate.toLocaleDateString('en-US') + ' ~ ' + endDate.toLocaleDateString('en-US')
      }
      if (!data.appId) {
        sub.appId = null
      }
      return sub
    },
    computePrice (sub) {
      this.$nextTick(() => {
        sub.price = sub.months * this.unitPrice
        sub.priceLabel = '$' + sub.price.toFixed(2)
      })
    },
    deleteSubscription (sub) {
      var confirm = {
        title: 'Delete subscription',
        message: 'Are you sure to remove this subscription "' + sub.name + '"?',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.deleteSubscriptionConfirmed,
          args: [sub]
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    deleteSubscriptionConfirmed (sub) {
      var message = {subscriptionId: sub.id}
      this.$http.post(this.server + '/api/subscription/delete-subscription', message).then(resp => {
        var idx = this.subscriptions.indexOf(sub)
        this.subscriptions.splice(idx, 1)
      }).catch(err => {
        this.error = err.body
      }).finally(() => {
        this.creating = false
      })
    },
    openSubscription (sub) {
      if (sub.status != 'Not started') {
        this.$router.push('/subscription/' + sub.id)
      }
    },
    launchApp (sub) {
      this.createAppModel = {
        opened: true,
        subscriptionId: sub.id,
      }
    },
    closeCreateAppModal (appId) {
      if (appId) {
        var subId = this.createAppModel.subscriptionId
        for (var sub of this.subscriptions) {
          if (sub.id == subId) {
            sub.appId = appId
          }
        }
        this.waitForAppStarted(this.createAppModel.subscriptionId)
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
    getSubscriptionApp (subId) {
      this.refreshing = true
      this.$http.get(this.server + '/api/subscription/get-sub-app/' + subId).then(resp => {
        var app = resp.body
        if (app.status == 'Creating' || app.status == 'Initializing') {
          var interval = this.intervalMap[subId]
          if (!interval) {
            this.waitForAppStarted(subId)
          }
        } else if (app.status == 'Deleting') {
          var interval = this.intervalMap[subId]
          if (!interval) {
            this.waitForAppDeleted(subId)
          }
        }
        if (app.status == 'Deleted') {
          this.subAppMap[subId] = null
          for (var sub of this.subscriptions) {
            if (sub.id == subId) {
              sub.appId = null
            }
          }
        } else {
          this.subAppMap[subId] = app
        }
        this.refreshing = false
      }).catch(err => {
        this.subAppMap[subId] = null
        for (var sub of this.subscriptions) {
          if (sub.id == subId) {
            sub.appId = null
          }
        }
        this.error = err.body
        this.refreshing = false
      })
    },
    stopDevBox (app) {
      var confirm = {
        title: 'Stop dev box',
        message: 'Are you sure to stop this dev box? The dev box can be restarted later, but uncommitted changes currently on this dev box will be gone. ',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.stopDevBoxConfirmed,
          args: [app]
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    stopDevBoxConfirmed (app) {
      var subId = app.subscriptionId
      var appId = app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/stop-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        this.subAppMap[subId] = resp.body
        this.waitForDevBoxStopped(subId)
      }).catch(err => {
        this.error = err.body
      })
    },
    waitForDevBoxStopped (subId) {
      if (this.intervalMap[subId]) {
        return
      }
      var vm = this
      var newInterval = setInterval(() => {
        var app = vm.subAppMap[subId]
        if (app.devBox.status == 'Terminated') {
          var interval = vm.intervalMap[subId]
          clearInterval(interval)
          vm.intervalMap[subId] = null
        } else {
          vm.getSubscriptionApp(subId)
        }
      }, 5000);
      Vue.set(this.intervalMap, subId, newInterval)
    },
    startDevBox (app) {
      var confirm = {
        title: 'Start dev box',
        message: 'Are you sure to start this dev box? This may take a couple of minute for the dev box ready.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.startDevBoxConfirmed,
          args: [app]
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    startDevBoxConfirmed (app) {
      var subId = app.subscriptionId
      var appId = app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/start-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        this.subAppMap[subId] = resp.body
        this.waitForDevBoxStarted(subId)
      }).catch(err => {
        this.error = err.body
      })
    },
    waitForDevBoxStarted (subId) {
      if (this.intervalMap[subId]) {
        return
      }
      var vm = this
      var newInterval = setInterval(() => {
        var app = vm.subAppMap[subId]
        if (app.devBox.status == 'Ready') {
          var interval = vm.intervalMap[subId]
          clearInterval(interval)
          vm.intervalMap[subId] = null
        } else {
          vm.getSubscriptionApp(subId)
        }
      }, 5000);
      Vue.set(this.intervalMap, subId, newInterval)
    },
    deleteApp (app) {
      var confirm = {
        title: 'Delete app',
        message: 'Are you sure to delete this app "' + app.name + '"? This will delete all the resources of the app. And this action CANNOT be undone.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.deleteAppConfirmed,
          args: [app]
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    deleteAppConfirmed (app) {
      var subId = app.subscriptionId
      var appId = app.id
      var message = {}
      this.$http.post(this.server + '/api/subscription/delete-subscription-app/' + subId + '/' + appId, message).then(resp => {
        this.waitForAppDeleted(subId)
      }).catch(err => {
        this.error = err.body
      })
    },
    waitForAppDeleted (subId) {
      if (this.intervalMap[subId]) {
        return
      }
      var vm = this
      var newInterval = setInterval(() => {
        var app = vm.subAppMap[subId]
        if (!app || app.status == 'Deleted' || app.status == 'Failed') {
          var interval = vm.intervalMap[subId]
          clearInterval(interval)
          vm.intervalMap[subId] = null
        } else {
          vm.getSubscriptionApp(subId)
        }
      }, 5000);
      Vue.set(this.intervalMap, subId, newInterval)
    },
  },
  mounted () {
    this.$nextTick(() => {
      if (this.token) {
        this.waiting = true
        this.$http.get(this.server + '/api/subscription/get-user-subscriptions').then(resp => {
          var subscriptions = resp.body.map(this.makeSubscription)
          var subAppMap = {}
          var intervalMap = {}
          for (var sub of subscriptions) {
            subAppMap[sub.id] = null
            intervalMap[sub.id] = null
          }
          this.subAppMap = subAppMap
          this.intervalMap = intervalMap
          this.subscriptions = subscriptions
          for (var sub of subscriptions) {
            if (sub.status != 'Expired' && sub.appId) {
              let subId = sub.id
              this.getSubscriptionApp(subId)
            }
          }
        }).catch(err => {
          this.error = err.body
        }).finally(() => {
          this.waiting = false
        })
      }
    })
  },
  unmounted () {
    
  },
}
</script>

<style scoped>
.period-help {
  position: relative;
  top: -10px;
}
.status-tag {
  position: relative;
  top: 3px;
}

.status-spinner {
  position: relative;
  top: 4px;
}

.static-field-value {
  position: relative;
  top: -2px;
}

.app-url {
  position: relative;
  top: 6px;
}

.admin-email {
  text-overflow: ellipsis;
}

.dev-box-help {
  position: relative;
  top: 6px;
}

.del-dev-box {
  position: relative;
  top: 6px;
  left: 20px;
}

.start-dev-box {
  position: relative;
  top: 5px;
  left: 10px;
}

</style>
