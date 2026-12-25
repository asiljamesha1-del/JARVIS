const { WORKSPACE_OPERATIONS, WORKSPACE_ID_PATTERN } = require('./backendManager.cjs')

function isTrustedWorkspaceSender(event, mainWebContents, isDevelopment) {
  if (
    !event ||
    event.sender !== mainWebContents ||
    event.senderFrame !== mainWebContents?.mainFrame
  ) {
    return false
  }
  try {
    const url = new URL(event.senderFrame.url)
    if (isDevelopment) {
      return (
        url.protocol === 'http:' &&
        url.hostname === '127.0.0.1' &&
        url.port === '5173' &&
        !url.username &&
        !url.password
      )
    }
    return (
      url.protocol === 'jarvis:' &&
      url.hostname === 'app' &&
      !url.port &&
      !url.username &&
      !url.password
    )
  } catch {
    return false
  }
}

function parseWorkspaceAuthorizationRequest(value) {
  if (
    typeof value !== 'object' ||
    value === null ||
    Array.isArray(value) ||
    Object.keys(value).length !== 2 ||
    typeof value.workspaceId !== 'string' ||
    !WORKSPACE_ID_PATTERN.test(value.workspaceId) ||
    typeof value.operation !== 'string' ||
    !WORKSPACE_OPERATIONS.has(value.operation)
  ) {
    throw new Error('Malformed workspace authorization request.')
  }
  return { workspaceId: value.workspaceId, operation: value.operation }
}

async function handleWorkspaceAuthorization({
  event,
  mainWebContents,
  isDevelopment,
  backendManager,
}, payload) {
  if (!isTrustedWorkspaceSender(event, mainWebContents, isDevelopment)) {
    throw new Error('Untrusted workspace authorization request.')
  }
  const request = parseWorkspaceAuthorizationRequest(payload)
  return backendManager.authorizeWorkspaceOperation(
    request.workspaceId,
    request.operation,
  )
}

module.exports = {
  handleWorkspaceAuthorization,
  isTrustedWorkspaceSender,
  parseWorkspaceAuthorizationRequest,
}
