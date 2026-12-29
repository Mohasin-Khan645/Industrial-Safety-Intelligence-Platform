import { Component, StrictMode, type ReactNode } from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './styles.css'

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true }
  }

  render() {
    if (this.state.failed) return <main className="not-found"><div className="not-found-mark">!</div><div className="eyebrow">WORKSPACE ERROR</div><h1>This view could not be loaded.</h1><p>Reload the workspace to try again. Any saved demo records remain in this browser.</p><button className="button button-primary button-md" onClick={() => window.location.reload()}>Reload workspace</button></main>
    return this.props.children
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary><BrowserRouter><App /></BrowserRouter></ErrorBoundary>
  </StrictMode>,
)
