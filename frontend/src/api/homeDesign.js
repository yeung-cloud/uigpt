import http from './http'

export const listHomeProjects = () => http.get('/home-design/projects')

export const createHomeProject = (body) => http.post('/home-design/projects', body)

export const getHomeProject = (projectId) =>
  http.get(`/home-design/projects/${encodeURIComponent(projectId)}`)

export const patchHomeProject = (projectId, body) =>
  http.patch(`/home-design/projects/${encodeURIComponent(projectId)}`, body)

export const addHomeFloor = (projectId, body = {}) =>
  http.post(`/home-design/projects/${encodeURIComponent(projectId)}/floors`, body)

export const patchHomeFloor = (projectId, floorId, body) =>
  http.patch(
    `/home-design/projects/${encodeURIComponent(projectId)}/floors/${encodeURIComponent(floorId)}`,
    body,
  )

export const deleteHomeFloor = (projectId, floorId) =>
  http.delete(
    `/home-design/projects/${encodeURIComponent(projectId)}/floors/${encodeURIComponent(floorId)}`,
  )

export const createHomeRoom = (projectId, floorId, body) =>
  http.post(
    `/home-design/projects/${encodeURIComponent(projectId)}/floors/${encodeURIComponent(floorId)}/rooms`,
    body,
  )

export const patchHomeRoom = (projectId, roomId, body) =>
  http.patch(
    `/home-design/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}`,
    body,
  )

export const deleteHomeRoom = (projectId, roomId) =>
  http.delete(
    `/home-design/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}`,
  )

export const proposeHomeLayout = (projectId) =>
  http.post(`/home-design/projects/${encodeURIComponent(projectId)}/layout-proposals`)

export const applyHomeLayout = (projectId, layoutPatch) =>
  http.post(`/home-design/projects/${encodeURIComponent(projectId)}/layout-proposals/apply`, {
    layoutPatch,
  })

export const submitHomeGeneration = (projectId, body) =>
  http.post(`/home-design/projects/${encodeURIComponent(projectId)}/generation-jobs`, body)

export const getHomeGenerationJob = (projectId, jobId) =>
  http.get(
    `/home-design/projects/${encodeURIComponent(projectId)}/generation-jobs/${encodeURIComponent(jobId)}`,
  )

export const getLatestActiveHomeGenerationJob = (projectId) =>
  http.get(`/home-design/projects/${encodeURIComponent(projectId)}/generation-jobs/active`)

export const cancelHomeGeneration = (projectId, jobId) =>
  http.post(
    `/home-design/projects/${encodeURIComponent(projectId)}/generation-jobs/${encodeURIComponent(jobId)}/cancel`,
  )

export const selectHomeGenerationItem = (projectId, itemId) =>
  http.post(
    `/home-design/projects/${encodeURIComponent(projectId)}/generation-items/${encodeURIComponent(itemId)}/select`,
  )

export const listHomeGenerationItems = (projectId) =>
  http.get(`/home-design/projects/${encodeURIComponent(projectId)}/generation-items`)

export const strictEditHomeGenerationItem = (projectId, itemId, body) =>
  http.post(
    `/home-design/projects/${encodeURIComponent(projectId)}/generation-items/${encodeURIComponent(itemId)}/strict-edit`,
    body,
  )

export const downloadHomeProjectZipUrl = (projectId) =>
  `/api/home-design/projects/${encodeURIComponent(projectId)}/download.zip`
