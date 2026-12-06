const TOOLS = new Set(['search_user_manuals', 'lookup_error_code', 'check_warranty_policy', 'propose_support_ticket']);
const STATUSES = new Set(['ok', 'error', 'no_result']);

export interface McpToolLog { tool: string; status: string }

export function normalizeTicketAction(action: unknown, proposalId: string): Record<string, unknown> | null {
  if (!action || typeof action !== 'object') return null;
  const value = action as Record<string, unknown>;
  const payload = value.payload;
  if (value.action !== 'create_ticket' || !payload || typeof payload !== 'object') return null;
  const p = payload as Record<string, unknown>;
  const allowed = new Set(['subject', 'description', 'product_model', 'error_code', 'steps_already_tried']);
  if (Object.keys(p).some((key) => !allowed.has(key))) return null;
  if (typeof p.subject !== 'string' || p.subject.trim() === '' || p.subject.length > 255) return null;
  if (typeof p.description !== 'string' || p.description.trim() === '' || p.description.length > 5000) return null;
  const optionalLimits = { product_model: 100, error_code: 50, steps_already_tried: 5000 };
  for (const [key, max] of Object.entries(optionalLimits)) {
    const value = p[key];
    if (value !== undefined && (typeof value !== 'string' || value.trim() === '' || value.length > max)) return null;
  }
  return { action: 'create_ticket', proposal_id: proposalId, payload: p };
}

export function normalizeToolLogs(input: unknown): McpToolLog[] {
  if (!input || typeof input !== 'object') return [];
  const logs = (input as Record<string, unknown>).logs;
  if (!Array.isArray(logs)) return [];
  return logs
    .filter((e): e is Record<string, unknown> => !!e && typeof e === 'object')
    .filter((e) => typeof e.tool === 'string' && TOOLS.has(e.tool) && typeof e.status === 'string' && STATUSES.has(e.status))
    .slice(0, 20)
    .map((e) => ({ tool: e.tool as string, status: e.status as string }));
}
