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
                            <div class="field is-narrow">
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
                            <div class="field is-narrow">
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
                            <div class="field is-narrow">
                              <div class="control">
                                <button class="button is-link" :class="{'is-loading': launching}" @click="launchApp(sub)">
                                  Launch App
                                </button>
                              </div>
                            </div>
                          </div>
                        </div>

                        <hr v-if="subAppMap[sub.id]" />

                        <div class="field is-horizontal" v-if="subAppMap[sub.id]">
                          <div class="field-label is-normal">
                            <label class="label">App</label>
                          </div>
                          <div class="field-body">
                            <div class="field is-narrow">
                              <div class="control">
                                <span class="tag is-medium status-tag" :class="{'is-success': subAppMap[sub.id].status == 'Active'}" v-if="!refreshing">
                                  {{ subAppMap[sub.id].status }}
                                </span>
                                <span class="icon status-spinner" v-else>
                                  <i class="fas fa-spinner fa-pulse"></i>
                                </span>
                              </div>
                              <p class="help is-info" v-if="subAppMap[sub.id].status != 'Active'">
                                It might take up to 5 minutes to launch your app ...
                              </p>
                              <button class="button" @click="stopDevBox(sub.id, subAppMap[sub.id].id)">Stop dev box</button>
                              <button class="button" @click="startDevBox(sub.id, subAppMap[sub.id].id)">Start dev box</button>
                              <button class="button" @click="deleteApp(sub.id, subAppMap[sub.id].id)">Delete app</button>
                            </div>
                          </div>
                        </div>

                        <div class="field is-horizontal" v-if="subAppMap[sub.id] && subAppMap[sub.id].status == 'Active'">
                          <div class="field-label is-normal">
                            <label class="label claw-label">App</label>
                          </div>
                          <div class="field-body">
                            <div class="field is-narrow">
                              <div class="control">
                                <a class="button is-ghost claw-url" target="_blank" :href="subAppMap[sub.id].url">
                                  <span>Secure App URL</span>
                                  <span class="icon is-small">
                                    <i class="fas fa-external-link-alt"></i>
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
import CreateAppModal from '../components/modals/CreateAppModal.vue';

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
      interval: null,
      refreshing: false,
      createAppModel: {
        opened: false,
        subscriptionId: null,
      }
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    token () {
      return this.$store.state.user.token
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
    closeCreateAppModal (result) {
      this.createAppModel = {
        opened: false,
        subscriptionId: null,
      }
    },
    refreshApp (subId) {
      if (this.interval) {
        return
      }
      this.interval = setInterval(() => {
        var app = this.subMappMap[subId]
        if (app.status == 'Active') {
          clearInterval(this.interval)
        }
        this.getSubscriptionApp(subId)
      }, 5000);
    },
    getSubscriptionApp (subId) {
      this.refreshing = true
      this.$http.get(this.server + '/api/subscription/get-sub-app/' + subId).then(resp => {
        this.subAppMap[subId] = resp.body
        this.refreshing = false
      }).catch(err => {
        this.error = err.body
        this.refreshing = false
      })
    },
    stopDevBox (subId, appId) {
      console.log(subId, appId)
      var message = {}
      this.waiting = true
      this.$http.post(this.server + '/api/subscription/stop-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        
        this.waiting = false
      }).catch(err => {
        this.error = err.body
        this.waiting = false
      })
    },
    startDevBox (subId, appId) {
      console.log(subId, appId)
      var message = {}
      this.waiting = true
      this.$http.post(this.server + '/api/subscription/start-sub-app-dev-box/' + subId + '/' + appId, message).then(resp => {
        this.waiting = false
      }).catch(err => {
        this.error = err.body
        this.waiting = false
      })
    },
    deleteApp (subId, appId) {
      console.log(subId, appId)
      var message = {}
      this.waiting = true
      this.$http.post(this.server + '/api/subscription/delete-subscription-app/' + subId + '/' + appId, message).then(resp => {
        this.waiting = false
      }).catch(err => {
        this.error = err.body
        this.waiting = false
      })
    },
  },
  mounted () {
    this.$nextTick(() => {
      if (this.token) {
        this.waiting = true
        this.$http.get(this.server + '/api/subscription/get-user-subscriptions').then(resp => {
          var subscriptions = resp.body.map(this.makeSubscription)
          var subAppMap = {}
          for (var sub of subscriptions) {
            subAppMap[sub.id] = null
          }
          this.subAppMap = subAppMap
          this.subscriptions = subscriptions
          for (var sub of subscriptions) {
            if (sub.appId) {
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

.claw-label {
  position: relative;
  top: 2px;
}

.claw-url {
  padding-left: 0px !important;
}
</style>
