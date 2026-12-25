interface Window {
  jarvisDesktop?: {
    platform: string
    isDesktop: boolean
    checkWorkspaceAuthorization: (
      workspaceId: string,
      operation: 'workspace:read' | 'workspace:propose' | 'workspace:apply',
    ) => Promise<{ authorized: true }>
  }
}
