import http from './http'

export function listKnowledgeBases() {
  return http.get('/knowledge-bases')
}

/**
 * @param {{ name: string, description?: string }} body
 */
export function createKnowledgeBase(body) {
  return http.post('/knowledge-bases', body)
}

/**
 * @param {number|string} baseId
 */
export function deleteKnowledgeBase(baseId) {
  return http.delete(`/knowledge-bases/${encodeURIComponent(String(baseId))}`)
}

/**
 * @param {number|string} baseId
 * @param {{ page?: number, size?: number }} [params]
 */
export function listKnowledgeDocuments(baseId, params = {}) {
  return http.get(`/knowledge-bases/${encodeURIComponent(String(baseId))}/documents`, { params })
}

/**
 * @param {number|string} baseId
 * @param {string} pointId
 */
export function getKnowledgeDocument(baseId, pointId) {
  return http.get(
    `/knowledge-bases/${encodeURIComponent(String(baseId))}/documents/${encodeURIComponent(pointId)}`,
  )
}

/**
 * @param {number|string} baseId
 * @param {string} pointId
 */
export function deleteKnowledgeDocument(baseId, pointId) {
  return http.delete(
    `/knowledge-bases/${encodeURIComponent(String(baseId))}/documents/${encodeURIComponent(pointId)}`,
  )
}

/**
 * @param {number|string} baseId
 * @param {string[]} pointIds
 */
export function batchDeleteKnowledgeDocuments(baseId, pointIds) {
  return http.post(`/knowledge-bases/${encodeURIComponent(String(baseId))}/documents/batch-delete`, {
    pointIds,
  })
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

const IMPORT_POLL_MS = 1500
const IMPORT_MAX_WAIT_MS = 900_000

/**
 * @param {number|string} baseId
 * @param {FormData} formData
 * @returns {Promise<{ data: { imported: number } }>}
 */
export async function importKnowledgeDocumentsFormData(baseId, formData) {
  const id = encodeURIComponent(String(baseId))
  const submit = await http.post(`/knowledge-bases/${id}/documents/import`, formData, {
    timeout: 300_000,
  })
  if (submit.status === 202) {
    const taskId = submit.data?.taskId
    if (!taskId || typeof taskId !== 'string') {
      throw new Error('服务器未返回任务编号')
    }
    const deadline = Date.now() + IMPORT_MAX_WAIT_MS
    while (Date.now() < deadline) {
      await sleep(IMPORT_POLL_MS)
      const { data } = await http.get(
        `/knowledge-bases/${id}/import-tasks/${encodeURIComponent(taskId)}`,
        { timeout: 60_000 },
      )
      if (data.status === 'SUCCEEDED') {
        return { data: { imported: data.imported ?? 0 } }
      }
      if (data.status === 'FAILED') {
        throw new Error(data.error || '导入失败')
      }
    }
    throw new Error('导入等待超时，请稍后在知识库列表中确认是否已写入')
  }
  if (submit.status === 200 && submit.data != null && typeof submit.data.imported === 'number') {
    return submit
  }
  throw new Error('意外的导入响应')
}
