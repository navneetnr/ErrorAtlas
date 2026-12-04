import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './index.css'

class AppErrorBoundary extends React.Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('ErrorAtlas UI render failure', error, info.componentStack)
  }

  render() {
    if (this.state.error) {
      return <main className="main-content"><section className="panel" role="alert">
        <h1>ErrorAtlas could not render this view</h1>
        <p>{this.state.error.message || 'An unexpected interface error occurred.'}</p>
        <button className="button primary" onClick={() => window.location.reload()}>Reload application</button>
      </section></main>
    }
    return this.props.children
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode><AppErrorBoundary><BrowserRouter><App /></BrowserRouter></AppErrorBoundary></React.StrictMode>,
)
