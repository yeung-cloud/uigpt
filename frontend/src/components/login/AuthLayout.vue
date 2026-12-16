<script setup>
import { RouterLink } from 'vue-router'

defineProps({
  title: { type: String, required: true },
  description: { type: String, default: '' },
})
</script>

<template>
  <div class="auth-layout">
    <aside class="auth-brand">
      <RouterLink class="auth-wordmark" to="/chat" aria-label="UIGPT 对话首页">
        <span>UI</span><span>GPT</span>
      </RouterLink>
      <RouterLink class="auth-home" to="/chat">
        返回对话
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
          <path d="M5 12h14m-6-6 6 6-6 6" />
        </svg>
      </RouterLink>
    </aside>
    <main class="auth-body">
      <div class="auth-content">
        <header class="auth-heading">
          <h1>{{ title }}</h1>
          <p v-if="description">{{ description }}</p>
        </header>
        <slot />
      </div>
    </main>
  </div>
</template>

<style src="./auth-layout.css" />
