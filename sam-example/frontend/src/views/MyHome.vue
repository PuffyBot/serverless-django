<template>
  <div class="container my-page-body">
    <section class="section" v-if="!token">
      <user-box />
    </section>

    <section class="section" v-if="token">
      <h1 class="title is-5">Home</h1>
      <h2 class="subtitle is-6 mt-2">
        Welcome back, {{ username || 'User' }}!
      </h2>
    </section>
    
  </div>
</template>

<script>
import Vue from 'vue'
import UserBox from '../components/user-form/UserBox.vue'

export default {
  name: 'my-home',
  components: {
    UserBox
  },
  data () {
    return {
    }
  },
  computed: {
    server () {
      return this.$store.state.config.server
    },
    token () {
      return this.$store.state.user.token
    },
    username () {
      return this.$store.state.user.username
    },
    email () {
      return this.$store.state.user.email
    },
    groups () {
      return this.$store.state.user.groups
    },
    isAdmin () {
      return this.$store.state.user.isAdmin
    },
  },
  methods: {
  },
  mounted () {
  },
  unmounted () {
  },
}
</script>

<style scoped>

</style>
