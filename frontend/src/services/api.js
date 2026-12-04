import axios from 'axios'

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || '', timeout: 180000 })
export const getOverview = () => api.get('/api/dashboard/overview').then(r => r.data)
export const getRepositories = () => api.get('/api/repositories').then(r => r.data.repositories)
export const getRepository = id => api.get(`/api/repositories/${id}`).then(r => r.data)
export const analyzeRepository = payload => api.post('/api/repositories/analyze', payload).then(r => r.data)
export const getErrors = params => api.get('/api/errors', { params }).then(r => r.data)
export const getGithubIssues = payload => api.post('/api/github/issues', payload).then(r => r.data)
export const testGithub = () => api.get('/api/github/test').then(r => r.data)
export const getGithubDiagnostics = () => api.get('/api/github/diagnostics').then(r => r.data)
export const getMlStatus = () => api.get('/api/ml/status').then(r => r.data)
export function errorMessage(error) {
  const detail = error?.response?.data?.detail
  return typeof detail === 'string' ? detail : detail?.message || error?.response?.data?.errors?.[0] || error?.message || 'Request failed.'
}
