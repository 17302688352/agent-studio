import assert from 'node:assert/strict'
import { test } from 'node:test'
import { DraftConflict, streamChat } from '../src/chat-stream.ts'

const encoder = new TextEncoder()
const event = (name, data) => 'event: ' + name + '\ndata: ' + JSON.stringify(data) + '\n\n'
const delta = (content) => event('delta', { content })
const result = { model: 'offline', finish_reason: 'stop', usage: null }
const done = event('done', result)
const headers = { 'Content-Type': 'text/event-stream; charset=utf-8' }

function serve(t, chunks) {
  const body = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === 'string' ? encoder.encode(chunk) : chunk)
      }
      controller.close()
    },
  })
  return t.mock.method(globalThis, 'fetch', async () => new Response(body, { headers }))
}

async function consume() {
  const events = []
  for await (const item of streamChat('你好')) events.push(item)
  return events
}

test('中文、emoji 和空行逐字节到达，正文原样保留', async (t) => {
  const text = '  你🌏好\n\n"下一行" '
  const bytes = encoder.encode(delta(text) + done)
  const fetch = serve(t, Array.from(bytes, (byte) => Uint8Array.of(byte)))
  assert.deepEqual(await consume(), [{ type: 'delta', content: text }, { type: 'done', ...result }])
  const [url, init] = fetch.mock.calls[0].arguments
  assert.equal(url, '/api/chat/stream')
  assert.equal(init.method, 'POST')
  assert.equal(new Headers(init.headers).get('accept'), 'text/event-stream')
  assert.deepEqual(JSON.parse(init.body), { question: '你好' })
})

const target = { id: '00000000-0000-4000-8000-000000000001', revision: 2 }

test('草稿调试只提交问题与修订号，展示首段前确认实际版本', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () =>
    new Response(delta('结果') + done, { headers: { ...headers, 'X-Agent-Revision': '2' } }))
  const received = []
  for await (const item of streamChat('升级风险', undefined, target, r => received.push(r))) {
    received.push(item.type)
  }
  assert.deepEqual(received, [2, 'delta', 'done'])
  const [url, init] = fetch.mock.calls[0].arguments
  assert.equal(url, '/api/agents/' + target.id + '/debug/stream')
  assert.equal(init.method, 'POST')
  assert.deepEqual(JSON.parse(init.body), { question: '升级风险', revision: 2 })
})

test('响应版本与请求不一致时拒绝展示正文，并取消读取', async (t) => {
  let cancelled = false
  const body = new ReadableStream({
    start(controller) { controller.enqueue(encoder.encode(delta('其他版本'))) },
    cancel() { cancelled = true },
  })
  t.mock.method(globalThis, 'fetch', async () =>
    new Response(body, { headers: { ...headers, 'X-Agent-Revision': '3' } }))
  await assert.rejects(streamChat('升级风险', undefined, target).next(), /草稿版本/)
  assert.equal(cancelled, true)
})

test('草稿冲突交给编辑器处理，不自动重试或改用默认模型', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ detail: '版本冲突' }, { status: 409 }))
  await assert.rejects(streamChat('升级风险', undefined, target).next(), DraftConflict)
  assert.equal(fetch.mock.callCount(), 1)
})

test('同块多事件、多行 data、心跳和跨块 CRLF', async (t) => {
  const first = ': ping\n\nevent: delta\ndata: {\ndata: "content":"测试"}\n\n'
  const stream = (first + delta('！') + done).replaceAll('\n', '\r\n')
  serve(t, [stream.slice(0, -1), '\n'])
  assert.deepEqual(await consume(), [
    { type: 'delta', content: '测试' }, { type: 'delta', content: '！' }, { type: 'done', ...result },
  ])
})

test('第一条事件直接可用，提前退出会取消网络读取', async (t) => {
  let cancelled = false
  const body = new ReadableStream({
    start(controller) { controller.enqueue(encoder.encode(delta('首段'))) },
    cancel() { cancelled = true },
  })
  t.mock.method(globalThis, 'fetch', async () => new Response(body, { headers }))
  for await (const item of streamChat('问题')) {
    assert.equal(item.content, '首段')
    break
  }
  await new Promise(resolve => setImmediate(resolve))
  assert.ok(cancelled)
})

for (const [name, data] of [
  ['无 done 断流', delta('半句')],
  ['损坏的 JSON', 'event: delta\ndata: {\n\n' + done],
  ['无效的增量类型', delta(42) + done],
  ['缺少结束原因', event('done', { model: 'test' })],
  ['非法 Token 统计', event('done', { ...result, usage: { total_tokens: -1 } })],
  ['流内错误', event('error', { message: 'private' }) + done],
  ['损坏的 UTF-8', Uint8Array.of(0xff, ...encoder.encode('\n\n' + done))],
]) {
  test(name, async (t) => {
    serve(t, [data])
    await assert.rejects(consume(), err => !err.message.includes('private'))
  })
}

for (const [status, type] of [[200, 'text/html'], [422, 'application/json'], [503, 'text/plain']]) {
  test('拒绝非预期响应 ' + status, async (t) => {
    t.mock.method(globalThis, 'fetch', async () =>
      new Response(done, { status, headers: { 'content-type': type } }))
    await assert.rejects(consume())
  })
}
