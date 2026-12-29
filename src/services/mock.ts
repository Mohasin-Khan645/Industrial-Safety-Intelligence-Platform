import {
  auditRows, cameras, categories, detections, evidenceRows, factories, initialAlerts,
  initialIncidents, initialUsers, initialZones, modelVersions, pageMetadata, zones,
} from '../data'
import type { Alert, Camera, Detection, Incident, UserRecord } from '../data'

export { auditRows, cameras, categories, detections, evidenceRows, factories, initialAlerts, initialIncidents, initialUsers, initialZones, modelVersions, pageMetadata, zones }

export interface IntegrationResult { connected: false; message: string }

// Deterministic replacements for the API service during frontend development.
export const mockServices = {
  async listCameras(): Promise<Camera[]> { return structuredClone(cameras) },
  async listIncidents(): Promise<Incident[]> { return structuredClone(initialIncidents) },
  async listAlerts(): Promise<Alert[]> { return structuredClone(initialAlerts) },
  async listDetections(): Promise<Detection[]> { return structuredClone(detections) },
  async listUsers(): Promise<UserRecord[]> { return structuredClone(initialUsers) },
  async testCameraConnection(cameraId: string): Promise<IntegrationResult> {
    return { connected: false, message: `Connection test for ${cameraId} requires the configured backend service.` }
  },
  async prepareEvidenceDownload(evidenceId: string): Promise<IntegrationResult> {
    return { connected: false, message: `Evidence ${evidenceId} is not available until object storage is connected.` }
  },
}
