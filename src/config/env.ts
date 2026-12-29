const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL

export const appConfig = {
  apiBaseUrl: configuredBaseUrl?.replace(/\/$/, '') ?? '/api',
  isDemo: import.meta.env.VITE_DEMO_MODE !== 'false',
  appName: 'ORAF-YOLO',
} as const
