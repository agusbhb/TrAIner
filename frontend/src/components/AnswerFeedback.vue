<script setup>
import { computed } from 'vue'

const props = defineProps({
  result: { type: Object, required: true },
  feedback: { type: Object, default: null },
})
const eligible = computed(
  () => !props.result.es_correcta && !!props.result.respuesta_dada.trim(),
)
const explanation = computed(() =>
  eligible.value && typeof props.feedback?.feedback === 'string'
    ? props.feedback.feedback.trim()
    : '',
)
const theory = computed(() =>
  eligible.value &&
  typeof props.feedback?.etiqueta?.feedback_teorico === 'string'
    ? props.feedback.etiqueta.feedback_teorico.trim()
    : '',
)
</script>

<template>
  <div v-if="explanation || theory" class="answer-feedback">
    <div v-if="explanation" class="feedback-explanation">
      <h3>Sobre tu respuesta</h3>
      <p>{{ explanation }}</p>
    </div>
    <div v-if="theory" class="feedback-theory">
      <h3>Recuerda</h3>
      <p>{{ theory }}</p>
    </div>
  </div>
</template>
