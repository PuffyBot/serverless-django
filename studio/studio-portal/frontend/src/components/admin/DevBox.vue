<template>
  <div class="container my-page-body">
    <div v-if="token && isAdmin" class="p-3">
      <div v-if="waiting">
        <span class="icon is-medium is-size-4">
          <i class="fas fa-spinner fa-pulse"></i>
        </span>
      </div>

      <div v-if="error" class="notification is-danger is-light">
        <button class="delete" @click="error=''"></button>
        {{error}}
      </div>

      <div v-if="devBoxStatus">
        <section class="section">
          <h1 class="title is-5">Dev Box</h1>

          <div>
            <article class="message is-danger mb-6" v-if="!devBoxStatus.devBoxStateMachine">
              <div class="message-body">
                <strong>No <em>dev-box-launcher</em> stack in the same region of your AWS account</strong> <br>
                <span>Check out and deploy
                  <a href="https://github.com/jianghengle/serverless-django/tree/main/dev-box-launcher" target="_blank">
                    <em>dev-box-launcher</em>
                  </a>
                  <span> stack before you can launch your dev box.</span>
                </span>
              </div>
            </article>

            <article class="message is-danger mb-6" v-if="devBoxStatus.devBoxStateMachine && devBoxStatus.gitBucketName && !devBoxStatus.gitRemoteReady">
              <div class="message-body">
                <strong>Your Git repo has NOT been push to<em>S3 remote</em> yet</strong> <br>
                <span>Please run your git-push-s3.py like this
                  <a href="https://github.com/jianghengle/serverless-django/blob/main/sam-example/git-push-s3.py" target="_blank">
                    <em>one</em>
                  </a>
                  <span> in your repo to push it to S3 before you can launch your dev box.</span>
                </span>
              </div>
            </article>
          </div>

          <div v-if="canLaunchDevBox">
            <div class="field mb-6">
              <div class="control">
                <button class="button is-link" @click="launchDevBox">Launch dev box</button>
              </div>
              <p class="help is-info">This will launch an small EC2 instance, where AI can code the web app under your instructions.</p>
            </div>
          </div>

          <div v-if="devBoxStatus.status">
            <div>
              <div class="field">
                <label class="label">Status</label>
                <div class="control">
                  <span class="tag is-medium is-light" :class="{'is-success': devBoxStatus.status == 'Ready'}">
                    <span v-if="!checking">{{ devBoxStatus.status }}</span>
                    <span class="icon is-medium is-size-6" v-if="launching || terminating">
                      <i class="fas fa-spinner fa-pulse"></i>
                    </span>
                  </span>
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.url && devBoxStatus.status == 'Ready'">
                <label class="label">Url</label>
                <div class="control">
                  <a class="button is-ghost" :href="devBoxStatus.url" target="_blank">
                    <span>{{ devBoxStatus.url }}</span>
                    <span class="icon is-small">
                      <i class="fas fa-external-link-alt"></i>
                    </span>
                  </a>
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.instanceId">
                <label class="label">EC2 instance id</label>
                <div class="control">
                  <input class="input is-static" type="text" :value="devBoxStatus.instanceId">
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.roleArn">
                <label class="label">EC2 instance role</label>
                <div class="control">
                  <input class="input is-static" readonly type="text" :value="devBoxStatus.roleArn">
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.status == 'Ready'">
                <label class="label">Coding agent service</label>
                <div class="control">
                  <span class="tag is-medium is-light" :class="{'is-success': devBoxStatus.codingAgentService == 'active'}">{{ devBoxStatus.codingAgentService }}</span>
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.status == 'Ready'">
                <label class="label">Frontend service</label>
                <div class="control">
                  <span class="tag is-medium is-light" :class="{'is-success': devBoxStatus.frontendService == 'active'}">{{ devBoxStatus.frontendService }}</span>
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.status == 'Ready'">
                <label class="label">Backend service</label>
                <div class="control">
                  <span class="tag is-medium is-light" :class="{'is-success': devBoxStatus.backendService == 'active'}">{{ devBoxStatus.backendService }}</span>
                </div>
              </div>

              <div class="field" v-if="devBoxStatus.gitRemoteReady">
                <label class="label">S3 repo</label>
                <div class="control">
                  <input class="input is-static" readonly type="text" :value="'s3://' + devBoxStatus.gitBucketName + '/' + devBoxStatus.repo">
                </div>
                <p class="help is-info">Use <a href="https://github.com/awslabs/git-remote-s3" target="_blank">git-remote-s3</a> to pull or clone</p>
              </div>
            </div>
          </div>

          <div v-if="canTerminateDevBox">
            <div class="field mt-6">
              <div class="control">
                <button class="button is-danger is-light" @click="terminateDevBox">Terminate dev box</button>
              </div>
            </div>
          </div>
        </section>
      </div>

    </div>
  </div>
</template>

<script>

export default {
  name: 'DevBox',
  data () {
    return {
      waiting: false,
      error: null,
      devBox: null,
      devBoxStatus: null,
      launching: false,
      checking: false,
      terminating: false,
    }
  },
  computed: {
    token () {
      return this.$store.state.user.token
    },
    server () {
      return this.$store.state.config.server
    },
    isAdmin () {
      return this.$store.state.user.isAdmin
    },
    adminPrefix () {
      return this.$store.state.config.adminPrefix
    },
    launcherReady () {
      return this.devBoxStatus && this.devBoxStatus.devBoxStateMachine
        && this.devBoxStatus.gitBucketName && this.devBoxStatus.gitRemoteReady
    },
    canLaunchDevBox () {
      if (!this.launcherReady || this.launching) {
        return false
      }
      if (this.devBoxStatus.url) {
        return false
      }
      if (this.devBoxStatus.status && this.devBoxStatus.status != 'Terminated') {
        return false
      }
      return true
    },
    canTerminateDevBox () {
      return this.devBoxStatus.status && this.devBoxStatus.status == 'Ready' && !this.terminating
    },
  },
  methods: {
    getDevBoxStatus () {
      this.waiting = true
      this.$http.get(this.server + this.adminPrefix + 'get-dev-box-status').then(resp => {
        this.devBoxStatus = resp.body
        this.waiting = false
      }, err => {
        this.error = err.body
        this.waiting = false
        this.$router.push('/')
      })
    },
    launchDevBox () {
      if (!this.canLaunchDevBox) {
        return
      }
      var confirm = {
        title: 'Launch dev box',
        message: 'Are you sure to launch a dev box for this web app? This will launch a small EC2 instance in your AWS account and run AI agent there to code your web app. It might take a couple of minutes to have it ready. And you can terminate it later any time.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.launchDevBoxConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    launchDevBoxConfirmed () {
      this.launching = true
      var message = {
        apiServer: 'https://' + window.location.hostname
      }
      this.$http.post(this.server + this.adminPrefix + '/launch-dev-box', message).then(resp => {
        this.checkUntilStatus('Ready')
      }, err => {
        this.error = err.body
      })
    },
    terminateDevBox () {
      if (!this.canTerminateDevBox) {
        return
      }
      var confirm = {
        title: 'Terminate dev box',
        message: 'Are you sure to terminate the dev box? This will terminate the EC2 instance. Uncommited changes will be gone. You can always launch a new one later.',
        button: 'Yes, I am sure.',
        callback: {
          context: this,
          method: this.terminateDevBoxConfirmed,
          args: []
        }
      }
      this.$store.commit('modals/openConfirmModal', confirm)
    },
    terminateDevBoxConfirmed () {
      this.terminating = true
      var message = {
        apiServer: 'https://' + window.location.hostname
      }
      this.$http.post(this.server + this.adminPrefix + '/terminate-dev-box', message).then(resp => {
        this.checkUntilStatus('Terminated')
      }, err => {
        this.error = err.body
      })
    },
    checkUntilStatus (status) {
      this.checking = true
      this.$http.get(this.server + this.adminPrefix + 'get-dev-box-status').then(resp => {
        this.devBoxStatus = resp.body
        if (this.devBoxStatus.status != status) {
          var vm = this
          setTimeout(() => {
            vm.checkUntilStatus(status)
          }, 3000)
        } else {
          this.launching = false
          this.terminating = false
        }
        this.checking = false
      }, err => {
        this.checking = false
      })
    },
  },
  mounted () {
    this.$nextTick(() => {
      this.getDevBoxStatus()
    })
  },
}
</script>
