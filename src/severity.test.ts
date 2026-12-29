import { describe, expect, it } from 'vitest'
import { calculateSeveritySummary, filterIncidentsByScope, initialIncidents } from './data'

describe('shared incident severity calculations', () => {
  it('separates open, resolved and false-positive records without losing total distribution', () => {
    const summary = calculateSeveritySummary(initialIncidents)
    expect(summary).toMatchObject({
      total: 6,
      open: 4,
      resolved: 1,
      falsePositive: 1,
      bySeverity: { Critical: 1, High: 2, Medium: 2, Low: 1 },
      percentages: { Critical: 17, High: 33, Medium: 33, Low: 17 },
    })
    expect(summary.open + summary.resolved + summary.falsePositive).toBe(summary.total)
    expect(filterIncidentsByScope(initialIncidents, 'Open incidents')).toHaveLength(4)
    expect(filterIncidentsByScope(initialIncidents, 'Resolved incidents').map(item => item.status)).toEqual(['Resolved'])
  })

  it('returns finite zero values for an empty scope', () => {
    const summary = calculateSeveritySummary([])
    expect(summary).toMatchObject({ total: 0, open: 0, resolved: 0, falsePositive: 0 })
    expect(Object.values(summary.percentages)).toEqual([0, 0, 0, 0])
    expect(Object.values(summary.bySeverity)).toEqual([0, 0, 0, 0])
  })

  it('recalculates after a shared incident status or severity mutation', () => {
    const updated = initialIncidents.map(incident => incident.id === 'INC-2407' ? { ...incident, status: 'Resolved' as const, severity: 'Low' as const } : incident)
    const summary = calculateSeveritySummary(updated)
    expect(summary.open).toBe(3)
    expect(summary.resolved).toBe(2)
    expect(summary.bySeverity.Low).toBe(2)
    expect(summary.percentages.Low).toBe(33)
  })
})
