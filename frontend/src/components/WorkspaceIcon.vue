<script setup>
defineProps({ name: { type: String, required: true } })

const paths = {
  chat: 'M20 11.5a7.5 7.5 0 0 1-7.5 7.5H7l-4 2 1.3-4.7A7.5 7.5 0 1 1 20 11.5Z M8 10h7 M8 13h4',
  image: 'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Z M5 16l5-5 3 3 3-3 4 4 M15.8 7.6h.4',
  video: 'M4 7h11v11H4z M15 11l5-3v9l-5-3z',
  house: 'M3 11 12 4l9 7 M6 9v11h12V9 M10 20v-6h4v6',
  gallery: 'M6 5h14v14H6z M3 8v13h14 M7 16l4-5 3 3 2-2 4 4',
  book: 'M3 5c3-.8 6-.6 9 1.5C15 4.4 18 4.2 21 5v13c-3-.8-6-.6-9 1.5C9 17.4 6 17.2 3 18z M12 6.5v13',
  prompt: 'M5 4h14v16H5z M8 8h8 M8 12h8 M8 16h5',
  skills: 'm12 3 8 4.5v9L12 21l-8-4.5v-9z M4 7.5l8 4.5 8-4.5 M12 12v9',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z M5 20a7 7 0 0 1 14 0',
  mail: 'M3 5h18v14H3z M3 6l9 7 9-7',
  menu: 'M3 6h18 M3 12h18 M3 18h18',
  close: 'm6 6 12 12 M18 6 6 18',
  arrow: 'M5 12h14 M13 6l6 6-6 6',
  plus: 'M5 12h14 M12 5v14',
  history: 'M3.5 11a8.5 8.5 0 1 1 1 5 M3.5 5v6h6 M12 7v5l3.5 2',
  pen: 'm4 16 12-12 4 4L8 20H4z M14 6l4 4',
  code: 'm8 7-5 5 5 5 M16 7l5 5-5 5 M14 4l-4 16',
  brief: 'M5 3h11l3 3v15H5z M8 8h5 M8 12h8 M8 16h6',
}
</script>

<template>
  <svg class="workspace-icon" width="20" height="20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
