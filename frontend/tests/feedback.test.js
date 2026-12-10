// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import App from '../src/App.vue'
import { router } from '../src/router.js'
import { auth } from '../src/auth.js'
import { api, ApiError } from '../src/api.js'

let wrapper
const completed = {
  id: 'attempt',
  tema_id: 'topic',
  estado: 'completado',
  total_preguntas: 5,
  aciertos: 1,
  puntuacion: 2,
  preguntas: ['correct', 'wrong', 'blank', 'unrelated', 'unclassified'].map(
    (id) => ({
      pregunta_id: id,
      formato: 'fill_blanks',
      enunciado: `${id}: She ___ (play) every day.`,
    }),
  ),
  resultados: [
    {
      pregunta_id: 'correct',
      respuesta_dada: 'plays',
      es_correcta: true,
      respuestas_aceptadas: ['plays'],
    },
    {
      pregunta_id: 'wrong',
      respuesta_dada: 'play',
      es_correcta: false,
      respuestas_aceptadas: ['plays'],
    },
    {
      pregunta_id: 'blank',
      respuesta_dada: '  ',
      es_correcta: false,
      respuestas_aceptadas: ['plays'],
    },
    {
      pregunta_id: 'unrelated',
      respuesta_dada: 'hola',
      es_correcta: false,
      respuestas_aceptadas: ['plays'],
    },
    {
      pregunta_id: 'unclassified',
      respuesta_dada: 'xyz',
      es_correcta: false,
      respuestas_aceptadas: ['plays'],
    },
  ],
}
function feedback(estado = 'completado', changes = {}) {
  return {
    test_id: 'attempt',
    estado,
    error_codigo: null,
    reintentable: false,
    definitivo: false,
    reintento_en: null,
    resultados: [
      {
        pregunta_id: 'wrong',
        feedback: 'Con she, utiliza plays.',
        etiqueta: {
          codigo: 'concordancia_tercera_persona',
          nombre: 'Tercera persona',
          feedback_teorico: 'Con he, she o it, añade -s.',
        },
      },
      {
        pregunta_id: 'blank',
        feedback: null,
        etiqueta: {
          codigo: 'respuesta_vacia',
          nombre: 'Vacía',
          feedback_teorico: null,
        },
      },
      {
        pregunta_id: 'unrelated',
        feedback: null,
        etiqueta: {
          codigo: 'respuesta_no_relacionada',
          nombre: 'Ajena',
          feedback_teorico: null,
        },
      },
      { pregunta_id: 'unclassified', feedback: null, etiqueta: null },
    ],
    ...changes,
  }
}
function deferred() {
  let resolve
  let reject
  const promise = new Promise((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}
async function open(path = '/tests/attempt') {
  await router.push(path)
  wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
}
async function advance(ms) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}
function uiState() {
  return wrapper.get('.feedback-status [role=status]').attributes('data-state')
}
function gradeIsVisible() {
  expect(wrapper.text()).toContain('Puntuación: 2 / 10')
  expect(wrapper.text()).toContain('Aciertos: 1')
  expect(wrapper.text()).toContain('Errores: 4')
  expect(wrapper.text()).toContain('Tu respuesta: play')
  expect(wrapper.text()).toContain('Soluciones: plays')
}
beforeEach(async () => {
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'performance', 'Date'],
  })
  auth.logout()
  vi.spyOn(api, 'login').mockResolvedValue({
    access_token: 'memory-token',
    token_type: 'bearer',
    expires_in: 100,
  })
  vi.spyOn(api, 'profile').mockResolvedValue({
    nombre: 'Ana',
    perfil_academico: { asignatura_id: 's', nivel_id: 'n' },
  })
  vi.spyOn(api, 'subjects').mockResolvedValue([])
  vi.spyOn(api, 'test').mockResolvedValue(completed)
  vi.spyOn(api, 'feedback').mockResolvedValue(feedback())
  vi.spyOn(api, 'submitTest').mockResolvedValue(completed)
  vi.spyOn(api, 'saveDraft').mockImplementation(async (_id, body) => body)
  await auth.login({})
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  auth.logout()
  expect(vi.getTimerCount()).toBe(0)
  vi.useRealTimers()
  vi.restoreAllMocks()
})

it('muestra la nota inmediata mientras la consulta está suspendida', async () => {
  const waiting = deferred()
  api.feedback.mockReturnValue(waiting.promise)
  await open()
  gradeIsVisible()
  expect(uiState()).toBe('pendiente')
  expect(wrapper.find('.answer-feedback').exists()).toBe(false)
  waiting.resolve(feedback())
  await flushPromises()
  expect(wrapper.get('.feedback-explanation').text()).toContain(
    'Con she, utiliza plays.',
  )
  expect(wrapper.get('.feedback-theory').text()).toContain(
    'Con he, she o it, añade -s.',
  )
  gradeIsVisible()
  await advance(21000)
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it('oculta bloques nulos, códigos, nombres e identificadores del catálogo', async () => {
  await open()
  expect(wrapper.findAll('.answer-feedback')).toHaveLength(1)
  expect(wrapper.findAll('.feedback-explanation')).toHaveLength(1)
  expect(wrapper.findAll('.feedback-theory')).toHaveLength(1)
  for (const hidden of [
    'concordancia_tercera_persona',
    'respuesta_vacia',
    'respuesta_no_relacionada',
    'Tercera persona',
  ]) {
    expect(wrapper.text()).not.toContain(hidden)
  }
})
it.each(['explanation', 'theory', 'none'])(
  'muestra solo el contenido disponible: %s',
  async (kind) => {
    const data = feedback()
    if (kind !== 'explanation') data.resultados[0].feedback = null
    if (kind !== 'theory') data.resultados[0].etiqueta.feedback_teorico = null
    api.feedback.mockResolvedValue(data)
    await open()
    expect(wrapper.find('.feedback-explanation').exists()).toBe(
      kind === 'explanation',
    )
    expect(wrapper.find('.feedback-theory').exists()).toBe(kind === 'theory')
  },
)
it('renderiza texto seguro e ignora explicaciones para correctas o vacías', async () => {
  const attack =
    '<img src=x onerror="window.feedbackAttack=true"><script>alert(1)</script>'
  const data = feedback()
  data.resultados[0].feedback = attack
  data.resultados[0].etiqueta.feedback_teorico = attack
  data.resultados.push({
    pregunta_id: 'correct',
    feedback: 'NO_CORRECTA',
    etiqueta: null,
  })
  data.resultados[1].feedback = 'NO_VACIA'
  data.resultados[1].etiqueta.feedback_teorico = 'NO_TEORIA_VACIA'
  api.feedback.mockResolvedValue(data)
  await open()
  expect(wrapper.get('.feedback-explanation p').text()).toBe(attack)
  expect(wrapper.get('.feedback-theory p').text()).toBe(attack)
  expect(wrapper.find('img').exists()).toBe(false)
  expect(wrapper.find('script').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('NO_CORRECTA')
  expect(wrapper.text()).not.toContain('NO_VACIA')
  expect(wrapper.text()).not.toContain('NO_TEORIA_VACIA')
})
it('consulta pendiente, en curso y completado secuencialmente cada tres segundos', async () => {
  api.feedback
    .mockResolvedValueOnce(feedback('pendiente'))
    .mockResolvedValueOnce(feedback('en_curso'))
    .mockResolvedValue(feedback())
  await open()
  expect(uiState()).toBe('pendiente')
  expect(api.feedback).toHaveBeenCalledTimes(1)
  await advance(2999)
  expect(api.feedback).toHaveBeenCalledTimes(1)
  await advance(1)
  expect(uiState()).toBe('en_curso')
  await advance(3000)
  expect(uiState()).toBe('completado')
  await advance(30000)
  expect(api.feedback).toHaveBeenCalledTimes(3)
})
it.each([
  [
    'desactivado',
    { estado: 'error', error_codigo: 'feedback_desactivado', definitivo: true },
  ],
  [
    'error_terminal',
    { estado: 'error', error_codigo: 'proveedor_http_401', definitivo: true },
  ],
  ['no_disponible', { estado: null }],
])(
  'detiene la consulta ante %s sin mostrar códigos internos',
  async (state, changes) => {
    api.feedback.mockResolvedValue(feedback('completado', changes))
    await open()
    expect(uiState()).toBe(state)
    gradeIsVisible()
    expect(wrapper.text()).not.toContain('feedback_desactivado')
    expect(wrapper.text()).not.toContain('proveedor_http_401')
    await advance(21000)
    expect(api.feedback).toHaveBeenCalledTimes(1)
  },
)
it.each(['perfect', 'empty'])(
  'termina con no_necesario para un test %s',
  async (kind) => {
    const test = structuredClone(completed)
    test.resultados.forEach((result) => {
      result.es_correcta = kind === 'perfect'
      result.respuesta_dada = kind === 'perfect' ? 'plays' : ''
    })
    test.aciertos = kind === 'perfect' ? 5 : 0
    test.puntuacion = kind === 'perfect' ? 10 : 0
    api.test.mockResolvedValue(test)
    api.feedback.mockResolvedValue(feedback('no_necesario', { resultados: [] }))
    await open()
    expect(uiState()).toBe('no_necesario')
    expect(wrapper.find('.answer-feedback').exists()).toBe(false)
    await advance(21000)
    expect(api.feedback).toHaveBeenCalledTimes(1)
  },
)
it('continúa ante un fallo reintentable del worker y conserva la calificación', async () => {
  api.feedback
    .mockResolvedValueOnce(
      feedback('error', {
        error_codigo: 'proveedor_timeout',
        reintentable: true,
        definitivo: false,
      }),
    )
    .mockResolvedValue(feedback())
  await open()
  expect(uiState()).toBe('reintentando')
  gradeIsVisible()
  await advance(3000)
  expect(uiState()).toBe('completado')
  expect(api.feedback).toHaveBeenCalledTimes(2)
})
it.each([0, 408, 429, 503])(
  'reintenta el error HTTP/red %s dentro del límite',
  async (status) => {
    api.feedback
      .mockRejectedValueOnce(new ApiError('INTERNAL_DO_NOT_SHOW', status))
      .mockResolvedValue(feedback())
    await open()
    expect(uiState()).toBe('conexion')
    expect(wrapper.text()).not.toContain('INTERNAL_DO_NOT_SHOW')
    gradeIsVisible()
    await advance(3000)
    expect(uiState()).toBe('completado')
  },
)
it.each([403, 404, 409, 422])(
  'detiene el error HTTP definitivo %s',
  async (status) => {
    api.feedback.mockRejectedValue(new ApiError('INTERNAL_DO_NOT_SHOW', status))
    await open()
    expect(uiState()).toBe('error_terminal')
    await advance(21000)
    expect(api.feedback).toHaveBeenCalledTimes(1)
    gradeIsVisible()
  },
)
it('detiene tras siete consultas incluyendo la inicial, sin crear una octava', async () => {
  api.feedback.mockResolvedValue(feedback('pendiente', { resultados: [] }))
  await open()
  await advance(18000)
  expect(api.feedback).toHaveBeenCalledTimes(7)
  expect(uiState()).toBe('tiempo_agotado')
  await advance(30000)
  expect(api.feedback).toHaveBeenCalledTimes(7)
  gradeIsVisible()
})
it('respeta los 21 segundos aunque una petición no termine e ignora su respuesta tardía', async () => {
  const waiting = deferred()
  api.feedback
    .mockResolvedValueOnce(feedback('pendiente', { resultados: [] }))
    .mockReturnValue(waiting.promise)
  await open()
  await advance(3000)
  const signal = api.feedback.mock.calls[1][2]
  await advance(17999)
  expect(uiState()).toBe('pendiente')
  expect(api.feedback).toHaveBeenCalledTimes(2)
  await advance(1)
  expect(uiState()).toBe('tiempo_agotado')
  expect(signal.aborted).toBe(true)
  waiting.resolve(feedback())
  await flushPromises()
  expect(uiState()).toBe('tiempo_agotado')
  expect(wrapper.find('.answer-feedback').exists()).toBe(false)
  gradeIsVisible()
})
it('no solapa peticiones y espera tres segundos desde cada respuesta', async () => {
  const waiting = deferred()
  api.feedback
    .mockReturnValueOnce(waiting.promise)
    .mockResolvedValue(feedback())
  await open()
  await advance(9000)
  expect(api.feedback).toHaveBeenCalledTimes(1)
  waiting.resolve(feedback('en_curso', { resultados: [] }))
  await flushPromises()
  await advance(2999)
  expect(api.feedback).toHaveBeenCalledTimes(1)
  await advance(1)
  expect(api.feedback).toHaveBeenCalledTimes(2)
  expect(uiState()).toBe('completado')
})
it('cancela consultas y temporizadores al desmontar sin cancelar trabajos del backend', async () => {
  const waiting = deferred()
  api.feedback.mockReturnValue(waiting.promise)
  await open()
  const signal = api.feedback.mock.calls[0][2]
  wrapper.unmount()
  wrapper = null
  expect(signal.aborted).toBe(true)
  expect(vi.getTimerCount()).toBe(1) // Solo la caducidad de la sesión en memoria.
  waiting.resolve(feedback())
  await flushPromises()
  await advance(21000)
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it('cancela el siguiente temporizador al abandonar la pantalla', async () => {
  api.feedback.mockResolvedValue(feedback('pendiente', { resultados: [] }))
  await open()
  await router.push('/')
  await flushPromises()
  await advance(21000)
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it('ignora el feedback del test anterior al reutilizar la vista para otro test', async () => {
  const waiting = deferred()
  api.feedback.mockReturnValueOnce(waiting.promise).mockResolvedValue(
    feedback('completado', {
      test_id: 'other',
      resultados: [],
    }),
  )
  await open()
  const signal = api.feedback.mock.calls[0][2]
  api.test.mockResolvedValue({ ...completed, id: 'other' })
  await router.push('/tests/other')
  await flushPromises()
  expect(signal.aborted).toBe(true)
  expect(api.feedback.mock.calls[1][0]).toBe('other')
  waiting.resolve(feedback())
  await flushPromises()
  expect(wrapper.find('.answer-feedback').exists()).toBe(false)
  expect(uiState()).toBe('completado')
  await advance(21000)
  expect(api.feedback).toHaveBeenCalledTimes(2)
})
it('ignora un fallo tardío del test anterior', async () => {
  const waiting = deferred()
  api.feedback.mockReturnValueOnce(waiting.promise).mockResolvedValue(
    feedback('completado', {
      test_id: 'other',
      resultados: [],
    }),
  )
  await open()
  api.test.mockResolvedValue({ ...completed, id: 'other' })
  await router.push('/tests/other')
  await flushPromises()
  waiting.reject(new ApiError('OLD_FAILURE', 503))
  await flushPromises()
  expect(uiState()).toBe('completado')
  expect(wrapper.text()).not.toContain('OLD_FAILURE')
})
it.each([
  null,
  {},
  feedback('unexpected'),
  feedback('completado', { test_id: 'foreign' }),
])('rechaza estado o identidad de respuesta incompatibles', async (data) => {
  api.feedback.mockResolvedValue(data)
  await open()
  expect(uiState()).toBe('error_terminal')
  gradeIsVisible()
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it('gestiona expiración de sesión sin exponer errores internos', async () => {
  api.feedback.mockRejectedValue(new ApiError('JWT_INTERNAL', 401))
  await open()
  expect(auth.state.authenticated).toBe(false)
  expect(router.currentRoute.value.name).toBe('login')
  expect(wrapper.text()).not.toContain('JWT_INTERNAL')
})
it('inicia feedback después de entregar, manteniendo el modal y las respuestas actuales', async () => {
  api.test.mockResolvedValue({
    ...completed,
    estado: 'pendiente',
    resultados: null,
    respuestas_borrador: [],
  })
  await open()
  expect(api.feedback).not.toHaveBeenCalled()
  await wrapper.get('#wrong').setValue('play')
  await wrapper.get('form').trigger('submit')
  await wrapper.get('dialog .primary-button').trigger('click')
  await flushPromises()
  gradeIsVisible()
  expect(uiState()).toBe('completado')
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it('no inicia feedback tras una carga que termina después de desmontar', async () => {
  const waiting = deferred()
  api.test.mockReturnValue(waiting.promise)
  await open()
  wrapper.unmount()
  wrapper = null
  waiting.resolve(completed)
  await flushPromises()
  expect(api.feedback).not.toHaveBeenCalled()
})

it('descarta respuestas fuera del plazo aunque el navegador retrase el temporizador', async () => {
  const waiting = deferred()
  api.feedback.mockReturnValue(waiting.promise)
  await open()
  vi.spyOn(performance, 'now').mockReturnValue(21001)
  waiting.resolve(feedback())
  await flushPromises()
  expect(uiState()).toBe('tiempo_agotado')
  expect(wrapper.find('.answer-feedback').exists()).toBe(false)
  expect(vi.getTimerCount()).toBe(1)
})
it('oculta textos vacíos y etiquetas de preguntas ajenas al resultado', async () => {
  const data = feedback()
  data.resultados[0].feedback = '   '
  data.resultados[0].etiqueta.feedback_teorico = '\n '
  data.resultados.push({
    pregunta_id: 'foreign',
    feedback: 'NO_MOSTRAR',
    etiqueta: null,
  })
  api.feedback.mockResolvedValue(data)
  await open()
  expect(wrapper.find('.answer-feedback').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('NO_MOSTRAR')
})
it('detiene una respuesta con resultados malformados sin perder la nota', async () => {
  api.feedback.mockResolvedValue(feedback('completado', { resultados: [null] }))
  await open()
  expect(uiState()).toBe('error_terminal')
  gradeIsVisible()
  await advance(21000)
  expect(api.feedback).toHaveBeenCalledTimes(1)
})
it.each(['resolve', 'reject'])(
  'ignora la entrega anterior al cambiar de test: %s',
  async (outcome) => {
    api.test.mockResolvedValue({
      ...completed,
      estado: 'pendiente',
      resultados: null,
      respuestas_borrador: [],
    })
    const delivery = deferred()
    api.submitTest.mockReturnValue(delivery.promise)
    await open()
    await wrapper.get('form').trigger('submit')
    await wrapper.get('dialog .primary-button').trigger('click')
    api.test.mockResolvedValue({ ...completed, id: 'other' })
    api.feedback.mockResolvedValue(
      feedback('completado', { test_id: 'other', resultados: [] }),
    )
    await router.push('/tests/other')
    await flushPromises()
    if (outcome === 'resolve') delivery.resolve(completed)
    else delivery.reject(new ApiError('OLD_SUBMISSION_ERROR', 503))
    await flushPromises()
    expect(api.feedback).toHaveBeenCalledTimes(1)
    expect(api.feedback.mock.calls[0][0]).toBe('other')
    expect(wrapper.text()).not.toContain('OLD_SUBMISSION_ERROR')
    expect(uiState()).toBe('completado')
  },
)
