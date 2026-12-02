<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import AuthImage from "./AuthImage.vue";
import { api } from "../services.js";
import { hasSpeech, playAudioStream, Recorder } from "../speech.js";

const props = defineProps({ conversation: { type: Object, required: true } });

const input = ref("");
const pendingText = ref(null); // the message being sent, shown before the reply arrives
const starting = ref(false); // waiting for the welcome message
const errors = ref([]); // shown in the chat, never part of the history
const recording = ref(false);
const transcribing = ref(false);
const messagesEl = ref(null);
const recorder = new Recorder();
const streamTranscript = import.meta.env.VITE_STREAM_STT === "true"; // words appear while recognized
const speechLimits = {
  minMs: Number(import.meta.env.VITE_STT_MIN_MS),
  minLevel: Number(import.meta.env.VITE_STT_MIN_LEVEL),
};

const streamSpeech = import.meta.env.VITE_STREAM_TTS === "true"; // play while it downloads
const speakingIndex = ref(null); // message being read aloud (or fetched), if any
let audio = null;
let download = null; // aborts the audio still being downloaded
let readToken = 0; // invalidates a read still waiting for its audio

const busy = () => pendingText.value !== null || starting.value;

// An empty query makes the assistant open the conversation with a welcome message.
async function welcome() {
  const sessionId = props.conversation.sessionId;
  starting.value = true;
  try {
    await props.conversation.start();
  } catch (error) {
    if (props.conversation.sessionId === sessionId) errors.value = [error.message];
  } finally {
    if (props.conversation.sessionId === sessionId) starting.value = false;
  }
}

function stopReading() {
  readToken++;
  speakingIndex.value = null;
  download?.abort();
  download = null;
  if (audio) {
    audio.pause();
    URL.revokeObjectURL(audio.src);
    audio = null;
  }
}

function failReading(token, error) {
  if (token !== readToken) return; // stopped on purpose (the aborted download throws too)
  stopReading();
  errors.value = [`Read aloud failed: ${error.message}`];
}

// Text to speech: click again to stop.
async function toggleReading(index) {
  if (speakingIndex.value === index) return stopReading();
  stopReading();
  const token = readToken;
  speakingIndex.value = index;
  try {
    const text = props.conversation.messages[index].content;
    if (streamSpeech) {
      download = new AbortController();
      const source = await api.synthesizeStream(text, download.signal);
      if (token !== readToken) return;
      const played = await playAudioStream(source);
      if (token !== readToken) return played.audio.pause();
      audio = played.audio;
      audio.onended = stopReading;
      played.done.catch((error) => failReading(token, error));
      return;
    }
    const blob = await api.synthesize(text);
    if (token !== readToken) return;
    audio = new Audio(URL.createObjectURL(blob));
    audio.onended = stopReading;
    await audio.play();
  } catch (error) {
    failReading(token, error);
  }
}

onBeforeUnmount(stopReading);

// A new conversation starts from a clean panel, with a new welcome message.
watch(
  () => props.conversation.sessionId,
  () => {
    stopReading();
    input.value = "";
    pendingText.value = null;
    errors.value = [];
    welcome();
  },
);

onMounted(welcome);

// Keep the latest message in view (again when its images finish loading and make it taller).
async function scrollDown() {
  await nextTick();
  messagesEl.value.scrollTop = messagesEl.value.scrollHeight;
}

watch(
  () => [
    props.conversation.messages.length,
    props.conversation.partial.length,
    pendingText.value,
    errors.value.length,
  ],
  scrollDown,
);

async function send() {
  const text = input.value.trim();
  if (!text || busy()) return;

  const sessionId = props.conversation.sessionId;
  input.value = "";
  errors.value = [];
  pendingText.value = text;
  try {
    await props.conversation.send(text);
  } catch (error) {
    // Nothing was added to the history: the text goes back in the box to be sent again.
    if (props.conversation.sessionId === sessionId) {
      input.value = text;
      errors.value = [error.message];
    }
  } finally {
    if (props.conversation.sessionId === sessionId) pendingText.value = null;
  }
}

// Speech to text: the transcript goes in the box, it is not sent.
async function toggleRecording() {
  if (!recording.value) {
    try {
      await recorder.start();
      recording.value = true;
    } catch (error) {
      errors.value = [`Microphone unavailable: ${error.message}`];
    }
    return;
  }

  recording.value = false;
  transcribing.value = true;
  try {
    const { blob, filename, durationMs, peak } = await recorder.stop();
    if (!hasSpeech({ peak, durationMs }, speechLimits)) {
      // Silence makes the speech model invent text: do not send it.
      errors.value = ["No speech detected, nothing was sent. Check your microphone and speak a bit longer."];
      return;
    }
    const before = input.value.trim();
    const join = (text) => [before, text.trim()].filter(Boolean).join(" ");
    let text;
    if (streamTranscript) {
      let partial = "";
      text = await api.transcribeStream(blob, filename, (delta) => (input.value = join((partial += delta))));
    } else {
      text = await api.transcribe(blob, filename);
    }
    text = text.trim();
    if (!text) {
      input.value = before;
      errors.value = ["No words were recognized. Try again."];
      return;
    }
    input.value = join(text);
  } catch (error) {
    errors.value = [`Speech to text failed: ${error.message}`];
  } finally {
    transcribing.value = false;
  }
}
</script>

<template>
  <section class="chat">
    <div ref="messagesEl" class="messages" aria-live="polite">
      <p v-if="!conversation.messages.length && pendingText === null && !starting" class="empty">
        The assistant could not open the conversation. Say hello to start.
      </p>
      <div v-for="(message, i) in conversation.messages" :key="i" class="message" :class="message.role">
        {{ message.content }}
        <button
          v-if="message.role === 'assistant'"
          type="button"
          class="read"
          :class="{ active: speakingIndex === i }"
          :title="speakingIndex === i ? 'Stop reading' : 'Read aloud'"
          :aria-label="speakingIndex === i ? 'Stop reading' : 'Read aloud'"
          @click="toggleReading(i)"
        >
          {{ speakingIndex === i ? "⏹" : "🔊" }}
        </button>
        <div v-if="message.images?.some((image) => conversation.isCurrent(image))" class="images">
          <template v-for="image in message.images" :key="`${image.kind}${image.id}`">
            <AuthImage
              v-if="conversation.isCurrent(image)"
              :class="`image-${image.kind}`"
              :src="conversation.imageUrl(image)"
              :alt="image.kind === 'references' ? `Reference ${image.id}` : `Concept version ${image.id}`"
              @load="scrollDown"
            />
          </template>
        </div>
      </div>
      <div v-if="starting" class="message assistant" :class="{ pending: !conversation.partial }">
        {{ conversation.partial || "…" }}
      </div>
      <template v-if="pendingText !== null">
        <div class="message user">{{ pendingText }}</div>
        <div class="message assistant" :class="{ pending: !conversation.partial }">
          {{ conversation.partial || "…" }}
        </div>
      </template>
      <div v-for="(error, i) in errors" :key="`e${i}`" class="message error">{{ error }}</div>
    </div>

    <form class="composer" @submit.prevent="send">
      <textarea
        v-model="input"
        rows="2"
        placeholder="Type your answer… (Enter to send)"
        @keydown.enter.exact.prevent="send"
      ></textarea>
      <button
        type="button"
        class="mic"
        :class="{ recording }"
        :disabled="transcribing"
        title="Dictate (the text is not sent)"
        @click="toggleRecording"
      >
        {{ transcribing ? "…" : recording ? "⏹" : "🎤" }}
      </button>
      <button type="submit" :disabled="pendingText !== null || starting">Send</button>
    </form>
  </section>
</template>
