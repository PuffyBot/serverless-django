<template>
  <div class="container my-page-body">
    <section class="section">
      <user-box />
    </section>
  </div>
</template>

<script>
import UserBox from './UserBox.vue'

export default {
  name: 'reset-password',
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
