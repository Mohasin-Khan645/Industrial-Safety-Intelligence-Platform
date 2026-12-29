import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { DetectionOverlay } from './components'

describe('normalized detection overlays', () => {
  it('clamps normalized boxes to the image bounds and labels the illustrative sample', () => {
    render(<DetectionOverlay detection={{ x: 89, y: 96, width: 50, height: 40, label: 'PPE compliance', confidence: 0.94, trackingId: 'TRK-082', severity: 'High' }} />)
    const box = screen.getByText('PPE compliance · 94%').parentElement as HTMLElement
    expect(box.classList.contains('detection-box')).toBe(true)
    expect(box.classList.contains('detection-high')).toBe(true)
    expect(box.style.left).toBe('89%')
    expect(box.style.top).toBe('96%')
    expect(box.style.width).toBe('11%')
    expect(box.style.height).toBe('4%')
    expect(screen.getByText('TRK-082')).toBeTruthy()
    expect(screen.getByLabelText('Illustrative detection overlay')).toBeTruthy()
  })

  it('clamps negative positions and keeps out of range dimensions inside the preview', () => {
    render(<DetectionOverlay detection={{ x: -8, y: -12, width: 130, height: 130, label: 'Access review', confidence: 0.8, trackingId: 'TRK-101', severity: 'Critical' }} />)
    const box = screen.getByText('Access review · 80%').parentElement as HTMLElement
    expect(box.style.left).toBe('0%')
    expect(box.style.top).toBe('0%')
    expect(box.style.width).toBe('100%')
    expect(box.style.height).toBe('100%')
  })
})
