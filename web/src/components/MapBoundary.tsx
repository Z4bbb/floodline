import { MapPinOff } from 'lucide-react'
import { Component, type ReactNode } from 'react'
import { EmptyState } from './ui'

/** Keeps a map failure inside the map area, so the queue and details keep working. */
export class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="flex h-full items-center justify-center p-6">
        <div className="max-w-sm rounded-xl border border-slate-200 bg-white shadow-sm">
          <EmptyState icon={MapPinOff} title="Map unavailable">
            The map could not be drawn in this browser. The queue and report details still work.
            Reload the page to try the map again.
          </EmptyState>
        </div>
      </div>
    )
  }
}
