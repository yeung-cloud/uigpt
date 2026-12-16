<script setup>
import paperStudy from '../../assets/paper-study.webp'
</script>

<template>
  <section class="chat-intro" aria-labelledby="new-conversation-title">
    <div class="chat-intro-copy">
      <h1 id="new-conversation-title">开始新对话<span aria-hidden="true">.</span></h1>
      <p>从一个问题开始，梳理想法、讨论设计，或一起读懂一段代码。</p>
    </div>
    <div class="chat-intro-image">
      <img :src="paperStudy" alt="" fetchpriority="high" width="720" height="480" />
    </div>
  </section>
</template>

<style scoped>
.chat-intro {
  display: grid;
  grid-template-columns: 1fr 1.08fr;
  min-height: clamp(220px, 26vw, 332px);
  overflow: hidden;
  border-radius: 12px;
  background: #f3f4f6;
}
.chat-intro-copy { display: flex; flex-direction: column; justify-content: center; padding: clamp(24px, 3.4vw, 48px); }
.chat-intro h1 { margin: 0; color: var(--text); font-size: clamp(34px, 4.6vw, 65px); font-weight: 700; letter-spacing: -.075em; line-height: 1.16; }
.chat-intro h1 span { color: var(--accent); padding-left: .035em; }
.chat-intro p { max-width: 23em; margin: 17px 0 0; color: #545a66; font-size: clamp(14px, 1.15vw, 16px); line-height: 1.85; }
.chat-intro-image { position: relative; min-width: 0; }
.chat-intro-image img { position: absolute; inset: 0; display: block; width: 100%; height: 100%; object-fit: cover; }
@media (max-width: 600px) {
  .chat-intro { grid-template-columns: 1.18fr 1fr; min-height: 178px; border-radius: 9px; }
  .chat-intro-copy { padding: 20px 16px; }
  .chat-intro h1 { font-size: clamp(27px, 7.5vw, 37px); }
  .chat-intro p { margin-top: 10px; font-size: 13px; line-height: 1.65; }
}
</style>
