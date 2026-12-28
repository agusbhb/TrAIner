import { computed, onBeforeUnmount, ref } from 'vue'
import { api } from './api.js'
import { auth } from './auth.js'

const INTERVAL_MS = 3000
const MAX_QUERIES = 7
const MAX_WAIT_MS = 21000
const messages = {
  pendiente:
    'Tu feedback pedagógico está pendiente. Tu nota ya está disponible.',
  en_curso: 'Estamos preparando las explicaciones de tus errores.',
  completado: 'El feedback pedagógico está listo.',
  no_necesario: 'No hay respuestas que requieran feedback pedagógico.',
  desactivado: 'El feedback pedagógico no está activado para este test.',
  no_disponible: 'Este test no dispone de feedback pedagógico.',
  reintentando:
    'Hubo una dificultad al preparar el feedback. Seguimos esperando.',
  conexion: 'No podemos consultar el feedback ahora. Volveremos a intentarlo.',
  error_terminal:
    'No se ha podido obtener el feedback. Tu resultado está guardado.',
  sesion: 'Tu sesión ha caducado. Inicia sesión de nuevo.',
  tiempo_agotado:
    'Se ha alcanzado el límite de espera. Tu resultado está guardado.',
}

function responseState(data, id) {
  if (data?.test_id !== id || !Array.isArray(data.resultados))
    return 'error_terminal'
  if (data.resultados.some((item) => typeof item?.pregunta_id !== 'string'))
    return 'error_terminal'
  if (data.estado === null) return 'no_disponible'
  if (data.estado === 'error') {
    if (data.error_codigo === 'feedback_desactivado') return 'desactivado'
    return data.reintentable === true && data.definitivo !== true
      ? 'reintentando'
      : 'error_terminal'
  }
  return ['pendiente', 'en_curso', 'completado', 'no_necesario'].includes(
    data.estado,
  )
    ? data.estado
    : 'error_terminal'
}

function requestErrorState(error) {
  const status = error.status ?? 0
  if (status === 401) return 'sesion'
  return status === 0 || status === 408 || status === 429 || status >= 500
    ? 'conexion'
    : 'error_terminal'
}

export function useTestFeedback() {
  const state = ref('inactivo')
  const results = ref(new Map())
  const message = computed(() => messages[state.value] ?? '')
  let current = null

  function stop() {
    if (!current) return
    clearTimeout(current.nextTimer)
    clearTimeout(current.deadlineTimer)
    current.controller.abort()
    current = null
  }

  function finish(run, nextState) {
    if (current !== run) return
    state.value = nextState
    stop()
  }

  function reset() {
    stop()
    state.value = 'inactivo'
    results.value = new Map()
  }

  function expired(run) {
    if (current !== run) return true
    if (performance.now() >= run.deadline) {
      finish(run, 'tiempo_agotado')
      return true
    }
    return false
  }

  async function poll(run) {
    if (expired(run)) return
    run.queries += 1
    try {
      const data = await auth.authenticated((token) =>
        api.feedback(run.id, token, run.controller.signal),
      )
      if (expired(run)) return
      state.value = responseState(data, run.id)
      if (state.value !== 'error_terminal') {
        results.value = new Map(
          data.resultados.map((item) => [item.pregunta_id, item]),
        )
      }
    } catch (error) {
      if (expired(run)) return
      state.value = requestErrorState(error)
    }
    if (
      !['pendiente', 'en_curso', 'reintentando', 'conexion'].includes(
        state.value,
      )
    ) {
      finish(run, state.value)
    } else if (run.queries >= MAX_QUERIES) {
      finish(run, 'tiempo_agotado')
    } else {
      run.nextTimer = setTimeout(() => poll(run), INTERVAL_MS)
    }
  }

  function start(id) {
    reset()
    state.value = 'pendiente'
    const run = {
      id,
      queries: 0,
      deadline: performance.now() + MAX_WAIT_MS,
      controller: new AbortController(),
      nextTimer: null,
      deadlineTimer: null,
    }
    current = run
    run.deadlineTimer = setTimeout(
      () => finish(run, 'tiempo_agotado'),
      MAX_WAIT_MS,
    )
    void poll(run)
  }

  onBeforeUnmount(stop)
  return { state, results, message, start, reset }
}
