<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import { api } from "../services.js";

// <img> cannot send the API key: the picture is fetched with it and shown from a local object URL.
// `data-src` keeps the API url (what is being shown). Other attributes and listeners (alt, class,
// @load) go to the <img>, which only gets its `src` once the picture is there.
const props = defineProps({ src: { type: String, required: true } });

const shown = ref(undefined);
let current = 0;

function release() {
  if (shown.value) URL.revokeObjectURL(shown.value);
  shown.value = undefined;
}

async function load(src) {
  const request = ++current;
  try {
    const objectUrl = await api.fetchImage(src);
    if (request !== current) return URL.revokeObjectURL(objectUrl); // a newer picture was asked
    release();
    shown.value = objectUrl;
  } catch {
    if (request === current) release(); // the alt text shows instead of the picture
  }
}

onMounted(() => load(props.src));
watch(() => props.src, load);
onBeforeUnmount(() => {
  current++;
  release();
});
</script>

<template>
  <img :src="shown" :data-src="src" />
</template>
