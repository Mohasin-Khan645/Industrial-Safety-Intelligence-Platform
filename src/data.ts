export type Severity = 'Critical' | 'High' | 'Medium' | 'Low'
export type IncidentStatus = 'Detected' | 'Investigating' | 'Mitigated' | 'Resolved' | 'False positive'
export type CameraStatus = 'Online' | 'Offline' | 'Maintenance'
export type CameraStreamStatus = 'connected' | 'disconnected' | 'unavailable'
export type CameraPreviewType = 'demonstration' | 'live' | 'unavailable'

export interface Camera {
  id: string
  name: string
  location: string
  factory: string
  building: string
  zone: string
  type: string
  status: CameraStatus
  resolution: string
  fps: number
  heartbeat: string
  /** Configuration switch; separate from the reported connection status. */
  enabled?: boolean
  /** Kept separate from hardware status. Demo records never claim a live stream. */
  streamStatus?: CameraStreamStatus
  previewType?: CameraPreviewType
  previewAsset?: string
}

export interface Incident {
  id: string
  title: string
  category: string
  severity: Severity
  status: IncidentStatus
  camera: string
  factory: string
  zone: string
  timestamp: string
  assignee: string
  description: string
  notes: string[]
  evidenceIds?: string[]
  /** Deterministic age bucket for local reporting; not a wall clock timestamp. */
  ageDays?: number
}

export interface Alert {
  id: string
  title: string
  severity: Severity
  source: string
  location: string
  timestamp: string
  status: 'Unread' | 'Acknowledged' | 'Escalated' | 'Dismissed'
  incident: string
}

export interface Detection {
  id: string
  category: string
  confidence: number
  camera: string
  zone: string
  timestamp: string
  tracking: string
  verification: 'Pending review' | 'Verified' | 'Dismissed'
  incident: string
  /** Deterministic age bucket for local reporting; not a wall clock timestamp. */
  ageDays?: number
}

export interface ModelVersion {
  version: string
  name: string
  status: 'Staged' | 'Active' | 'Archived'
  created: string
  note: string
}

export interface ZoneRecord {
  id: string
  name: string
  factory: string
  building: string
  floor: string
  risk: 'Normal' | 'Restricted' | 'High-risk' | 'Critical'
  cameras: number
  events: number
  description: string
}

export const severityConfig: Record<Severity, { color: string }> = {
  Critical: { color: '#e18b7d' },
  High: { color: '#e3a663' },
  Medium: { color: '#d8bd70' },
  Low: { color: '#8dbc95' },
}

export type IncidentScope = 'All incidents' | 'Open incidents' | 'Resolved incidents'
export interface SeveritySummary {
  total: number
  open: number
  resolved: number
  falsePositive: number
  bySeverity: Record<Severity, number>
  percentages: Record<Severity, number>
}

export function isOpenIncident(incident: Pick<Incident, 'status'>) {
  return incident.status !== 'Resolved' && incident.status !== 'False positive'
}

export function filterIncidentsByScope<T extends Pick<Incident, 'status'>>(incidents: T[], scope: IncidentScope) {
  if (scope === 'Open incidents') return incidents.filter(isOpenIncident)
  if (scope === 'Resolved incidents') return incidents.filter(incident => incident.status === 'Resolved')
  return incidents
}

export function calculateSeveritySummary(incidents: Incident[]): SeveritySummary {
  const bySeverity: Record<Severity, number> = { Critical: 0, High: 0, Medium: 0, Low: 0 }
  for (const incident of incidents) bySeverity[incident.severity] += 1
  const total = incidents.length
  return {
    total,
    open: incidents.filter(isOpenIncident).length,
    resolved: incidents.filter(incident => incident.status === 'Resolved').length,
    falsePositive: incidents.filter(incident => incident.status === 'False positive').length,
    bySeverity,
    percentages: Object.fromEntries(Object.entries(bySeverity).map(([severity, count]) => [severity, total ? Math.round(count / total * 100) : 0])) as Record<Severity, number>,
  }
}

export const factories = ['North Assembly', 'Foundry Complex', 'Packaging Centre']
export const zones = ['Assembly Line 2', 'Loading Bay', 'Press Room', 'Paint Shop', 'Warehouse A', 'Utilities']
export const categories = ['PPE compliance · demo', 'Restricted access · demo', 'Unsafe proximity · demo', 'Manual handling · demo']
export const initialZones: ZoneRecord[] = [
  { id: 'ZON-001', name: zones[0], factory: factories[0], building: 'Production Hall A', floor: 'Floor 1', risk: 'High-risk', cameras: 2, events: 18, description: 'Primary production line. Review local access controls and required PPE.' },
  { id: 'ZON-002', name: zones[1], factory: factories[0], building: 'Logistics', floor: 'Floor 1', risk: 'Restricted', cameras: 2, events: 12, description: 'Loading and dispatch movement area.' },
  { id: 'ZON-003', name: zones[2], factory: factories[1], building: 'Foundry', floor: 'Floor 1', risk: 'Normal', cameras: 2, events: 9, description: 'Press and furnace work area.' },
  { id: 'ZON-004', name: zones[3], factory: factories[1], building: 'Finishing', floor: 'Floor 1', risk: 'High-risk', cameras: 1, events: 7, description: 'Paint booth entry and finishing operations.' },
  { id: 'ZON-005', name: zones[4], factory: factories[2], building: 'Warehouse', floor: 'Floor 1', risk: 'Critical', cameras: 2, events: 11, description: 'Warehouse storage and vehicle routes.' },
  { id: 'ZON-006', name: zones[5], factory: factories[0], building: 'Utilities', floor: 'Floor 1', risk: 'Normal', cameras: 1, events: 4, description: 'Utilities corridor and service access.' },
]

export const cameras: Camera[] = [
  { id: 'CAM-001', name: 'Assembly East', location: 'Line 2 · East gantry', factory: factories[0], building: 'Production Hall A', zone: zones[0], type: 'Fixed dome', status: 'Online', resolution: '1920 × 1080', fps: 25, heartbeat: '8 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'assembly-east' },
  { id: 'CAM-002', name: 'Assembly West', location: 'Line 2 · West gantry', factory: factories[0], building: 'Production Hall A', zone: zones[0], type: 'Fixed dome', status: 'Online', resolution: '1920 × 1080', fps: 25, heartbeat: '12 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'assembly-west' },
  { id: 'CAM-003', name: 'Loading dock 01', location: 'Bay 1 · overhead', factory: factories[0], building: 'Logistics', zone: zones[1], type: 'PTZ', status: 'Online', resolution: '2560 × 1440', fps: 20, heartbeat: '5 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'loading-dock' },
  { id: 'CAM-004', name: 'Press cell A', location: 'Cell 4 · north wall', factory: factories[1], building: 'Foundry', zone: zones[2], type: 'Fixed bullet', status: 'Maintenance', resolution: '1920 × 1080', fps: 0, heartbeat: '18 min ago', streamStatus: 'unavailable', previewType: 'demonstration', previewAsset: 'press-cell' },
  { id: 'CAM-005', name: 'Paint booth entry', location: 'Booth 3 · entry', factory: factories[1], building: 'Finishing', zone: zones[3], type: 'Fixed dome', status: 'Online', resolution: '1920 × 1080', fps: 24, heartbeat: '9 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'paint-booth' },
  { id: 'CAM-006', name: 'Warehouse aisle 4', location: 'Aisle 4 · south', factory: factories[2], building: 'Warehouse', zone: zones[4], type: 'Wide-angle', status: 'Offline', resolution: '—', fps: 0, heartbeat: '2 hr ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'warehouse-aisle' },
  { id: 'CAM-007', name: 'Utilities corridor', location: 'Utility block · west', factory: factories[0], building: 'Utilities', zone: zones[5], type: 'Fixed bullet', status: 'Online', resolution: '1920 × 1080', fps: 25, heartbeat: '7 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'utilities-corridor' },
  { id: 'CAM-008', name: 'Pack line 3', location: 'Line 3 · overhead', factory: factories[2], building: 'Packaging Hall', zone: zones[0], type: 'Fixed dome', status: 'Online', resolution: '1920 × 1080', fps: 20, heartbeat: '14 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'packaging-line' },
  { id: 'CAM-009', name: 'Forklift crossing', location: 'Aisle junction · C', factory: factories[2], building: 'Warehouse', zone: zones[4], type: 'PTZ', status: 'Online', resolution: '2560 × 1440', fps: 20, heartbeat: '11 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'forklift-crossing' },
  { id: 'CAM-010', name: 'Foundry furnace 2', location: 'Furnace 2 · south', factory: factories[1], building: 'Foundry', zone: zones[2], type: 'Thermal capable', status: 'Online', resolution: '1920 × 1080', fps: 15, heartbeat: '19 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'foundry-furnace' },
  { id: 'CAM-011', name: 'Dispatch entrance', location: 'Dispatch · gate 2', factory: factories[0], building: 'Logistics', zone: zones[1], type: 'Fixed bullet', status: 'Online', resolution: '1920 × 1080', fps: 25, heartbeat: '6 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'dispatch-entrance' },
  { id: 'CAM-012', name: 'Packaging west', location: 'Hall 2 · west wall', factory: factories[2], building: 'Packaging Hall', zone: zones[0], type: 'Fixed dome', status: 'Online', resolution: '1920 × 1080', fps: 25, heartbeat: '10 sec ago', streamStatus: 'disconnected', previewType: 'demonstration', previewAsset: 'packaging-west' },
]

export const detections: Detection[] = [
  { id: 'DET-4821', category: categories[0], confidence: 0.94, camera: 'CAM-001', zone: zones[0], timestamp: '09:42:18', tracking: 'TRK-082', verification: 'Pending review', incident: 'INC-2408', ageDays: 0 },
  { id: 'DET-4820', category: categories[1], confidence: 0.87, camera: 'CAM-003', zone: zones[1], timestamp: '09:38:04', tracking: 'TRK-019', verification: 'Verified', incident: 'INC-2407', ageDays: 0 },
  { id: 'DET-4819', category: categories[2], confidence: 0.76, camera: 'CAM-009', zone: zones[4], timestamp: '09:31:52', tracking: 'TRK-146', verification: 'Pending review', incident: 'INC-2403', ageDays: 0 },
  { id: 'DET-4818', category: categories[0], confidence: 0.91, camera: 'CAM-005', zone: zones[3], timestamp: '09:26:11', tracking: 'TRK-042', verification: 'Verified', incident: 'INC-2406', ageDays: 1 },
  { id: 'DET-4817', category: categories[3], confidence: 0.69, camera: 'CAM-002', zone: zones[0], timestamp: '09:18:47', tracking: 'TRK-075', verification: 'Dismissed', incident: '—', ageDays: 4 },
  { id: 'DET-4816', category: categories[1], confidence: 0.88, camera: 'CAM-010', zone: zones[2], timestamp: '09:14:20', tracking: 'TRK-031', verification: 'Verified', incident: 'INC-2405', ageDays: 10 },
  { id: 'DET-4815', category: categories[2], confidence: 0.81, camera: 'CAM-008', zone: zones[0], timestamp: '09:07:03', tracking: 'TRK-066', verification: 'Pending review', incident: '—', ageDays: 21 },
  { id: 'DET-4814', category: categories[0], confidence: 0.97, camera: 'CAM-011', zone: zones[1], timestamp: '08:56:44', tracking: 'TRK-118', verification: 'Verified', incident: 'INC-2404', ageDays: 35 },
]

export const initialIncidents: Incident[] = [
  { id: 'INC-2408', title: 'Protective equipment review', category: categories[0], severity: 'High', status: 'Investigating', camera: 'CAM-001', factory: factories[0], zone: zones[0], timestamp: 'Today, 09:42', assignee: 'Maya Patel', description: 'A demonstration event was flagged for operator review. Confirm context and applicable site policy before disposition.', notes: ['Event assigned to Maya Patel for initial review.'], ageDays: 0 },
  { id: 'INC-2407', title: 'Loading bay access check', category: categories[1], severity: 'Critical', status: 'Detected', camera: 'CAM-003', factory: factories[0], zone: zones[1], timestamp: 'Today, 09:38', assignee: 'Unassigned', description: 'A demonstration category event was captured at the loading bay. Verify the scene with the source recording.', notes: [], ageDays: 0 },
  { id: 'INC-2406', title: 'Paint shop PPE review', category: categories[0], severity: 'Medium', status: 'Mitigated', camera: 'CAM-005', factory: factories[1], zone: zones[3], timestamp: 'Today, 09:26', assignee: 'Ravi Shah', description: 'Potential PPE compliance event for human verification.', notes: ['Shift supervisor notified.', 'Area check completed at 09:34.'], ageDays: 1 },
  { id: 'INC-2405', title: 'Foundry access verification', category: categories[1], severity: 'High', status: 'Resolved', camera: 'CAM-010', factory: factories[1], zone: zones[2], timestamp: 'Today, 09:14', assignee: 'Anika Rao', description: 'Access event reviewed against the active work permit.', notes: ['Permit confirmed; event closed as authorized work.'], ageDays: 10 },
  { id: 'INC-2404', title: 'Dispatch PPE review', category: categories[0], severity: 'Low', status: 'False positive', camera: 'CAM-011', factory: factories[0], zone: zones[1], timestamp: 'Today, 08:56', assignee: 'Maya Patel', description: 'Demonstration event reviewed; visual context was insufficient for a confirmed finding.', notes: ['Marked false positive after manual review.'], ageDays: 21 },
  { id: 'INC-2403', title: 'Warehouse crossing review', category: categories[2], severity: 'Medium', status: 'Investigating', camera: 'CAM-009', factory: factories[2], zone: zones[4], timestamp: 'Today, 08:41', assignee: 'Ravi Shah', description: 'Potential interaction near a vehicle route; review the crossing and site controls.', notes: ['Awaiting shift lead statement.'], ageDays: 35 },
]

export const initialAlerts: Alert[] = [
  { id: 'ALT-0912', title: 'High priority event requires review', severity: 'Critical', source: 'CAM-003 · Loading dock 01', location: 'North Assembly / Loading Bay', timestamp: '09:38:04', status: 'Unread', incident: 'INC-2407' },
  { id: 'ALT-0911', title: 'Protective equipment review', severity: 'High', source: 'CAM-001 · Assembly East', location: 'North Assembly / Assembly Line 2', timestamp: '09:42:18', status: 'Acknowledged', incident: 'INC-2408' },
  { id: 'ALT-0910', title: 'Camera heartbeat delayed', severity: 'Medium', source: 'CAM-006 · Warehouse aisle 4', location: 'Packaging Centre / Warehouse A', timestamp: '09:30:00', status: 'Unread', incident: '—' },
  { id: 'ALT-0909', title: 'Model review queue elevated', severity: 'Low', source: 'Inference service', location: 'Platform / System health', timestamp: '09:12:36', status: 'Escalated', incident: '—' },
  { id: 'ALT-0908', title: 'Paint shop event verified', severity: 'Medium', source: 'CAM-005 · Paint booth entry', location: 'Foundry Complex / Paint Shop', timestamp: '08:54:11', status: 'Dismissed', incident: 'INC-2406' },
]

export interface UserRecord { id: string; name: string; email: string; role: string; factory: string; status: 'Active' | 'Inactive'; lastLogin: string }
export const initialUsers: UserRecord[] = [
  { id: 'USR-001', name: 'Maya Patel', email: 'maya.patel@example.org', role: 'Safety officer', factory: factories[0], status: 'Active', lastLogin: 'Today, 08:14' },
  { id: 'USR-002', name: 'Ravi Shah', email: 'ravi.shah@example.org', role: 'Supervisor', factory: factories[1], status: 'Active', lastLogin: 'Today, 07:58' },
  { id: 'USR-003', name: 'Anika Rao', email: 'anika.rao@example.org', role: 'Administrator', factory: 'All facilities', status: 'Active', lastLogin: 'Yesterday, 18:42' },
  { id: 'USR-004', name: 'Dev Mehta', email: 'dev.mehta@example.org', role: 'Operator', factory: factories[2], status: 'Inactive', lastLogin: '18 Dec, 11:06' },
]

export const modelVersions: ModelVersion[] = [
  { version: '0.3.0-demo', name: 'ORAF-YOLO candidate', status: 'Staged', created: '29 Dec 2026', note: 'Evaluation values below are illustrative only.' },
  { version: '0.2.1-demo', name: 'Fusion ablation baseline', status: 'Archived', created: '12 Dec 2026', note: 'Local experiment record · not validated.' },
  { version: '0.1.0-demo', name: 'Initial integration stub', status: 'Archived', created: '03 Dec 2026', note: 'Integration scaffold.' },
]

export interface TableItem { id: string; [key: string]: string | number }

export const auditRows: TableItem[] = [
  { id: 'AUD-8001', user: 'Maya Patel', action: 'Incident assigned', resource: 'INC-2408', timestamp: 'Today, 09:44', ip: 'Backend pending' },
  { id: 'AUD-8000', user: 'Anika Rao', action: 'Session started', resource: 'Authentication', timestamp: 'Today, 08:14', ip: 'Backend pending' },
  { id: 'AUD-7999', user: 'Ravi Shah', action: 'Alert acknowledged', resource: 'ALT-0911', timestamp: 'Today, 08:02', ip: 'Backend pending' },
  { id: 'AUD-7998', user: 'Anika Rao', action: 'Camera settings viewed', resource: 'CAM-006', timestamp: 'Yesterday, 18:51', ip: 'Backend pending' },
  { id: 'AUD-7997', user: 'Maya Patel', action: 'Incident status changed', resource: 'INC-2406', timestamp: 'Yesterday, 17:22', ip: 'Backend pending' },
]

export const evidenceRows: TableItem[] = [
  { id: 'EVD-3018', file: 'DET-4821_snapshot.jpg', type: 'Detection snapshot', incident: 'INC-2408', camera: 'CAM-001', captured: 'Today, 09:42', size: '248 KB' },
  { id: 'EVD-3017', file: 'INC-2407_frame-03.jpg', type: 'Incident image', incident: 'INC-2407', camera: 'CAM-003', captured: 'Today, 09:38', size: '312 KB' },
  { id: 'EVD-3016', file: 'paint-shop_review.mp4', type: 'Video clip · demo', incident: 'INC-2406', camera: 'CAM-005', captured: 'Today, 09:26', size: '4.8 MB' },
  { id: 'EVD-3015', file: 'INC-2405_permit-note.pdf', type: 'Investigation attachment', incident: 'INC-2405', camera: 'CAM-010', captured: 'Today, 09:21', size: '86 KB' },
]

export const pageMetadata: Record<string, { title: string; description: string; eyebrow: string }> = {
  '/detections': { title: 'Detection intelligence', description: 'Inspect and verify events from the demonstration detection pipeline.', eyebrow: 'REVIEW WORKSPACE' },
  '/incidents': { title: 'Incident management', description: 'Coordinate investigation, mitigation and closure across facilities.', eyebrow: 'SAFETY OPERATIONS' },
  '/alerts': { title: 'Alert centre', description: 'Triage operational notifications and follow their acknowledgement state.', eyebrow: 'NOTIFICATION QUEUE' },
  '/cameras': { title: 'Camera management', description: 'Review camera inventory, placement and reported heartbeat.', eyebrow: 'DEVICE INVENTORY' },
  '/facilities': { title: 'Factories & zones', description: 'Explore the facility hierarchy and its operational risk profile.', eyebrow: 'SITE DIRECTORY' },
  '/analytics': { title: 'Analytics & reports', description: 'Review demonstration trends and prepare a filtered data export.', eyebrow: 'PERFORMANCE REVIEW' },
  '/evidence': { title: 'Evidence library', description: 'Find linked demonstration snapshots and investigation attachments.', eyebrow: 'CASE MATERIAL' },
  '/models': { title: 'AI model management', description: 'Manage model records and clearly labelled evaluation placeholders.', eyebrow: 'MODEL REGISTRY' },
  '/users': { title: 'Users & permissions', description: 'Manage demo account roles and access lifecycle states.', eyebrow: 'ACCESS CONTROL' },
  '/audit': { title: 'Audit logs', description: 'Review sample activity records. Authoritative audit data requires the backend.', eyebrow: 'ACTIVITY TRAIL' },
  '/health': { title: 'System health', description: 'Integration status is reported honestly until services are connected.', eyebrow: 'PLATFORM STATUS' },
  '/settings': { title: 'Settings', description: 'Configure local preferences and demonstration thresholds.', eyebrow: 'WORKSPACE CONFIGURATION' },
}
