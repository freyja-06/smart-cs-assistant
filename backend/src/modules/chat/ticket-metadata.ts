const TOOLS = new Set(['search_user_manuals', 'lookup_error_code', 'check_warranty_policy']);
const STATUSES = new Set(['ok', 'error', 'no_result']);
export function normalizeTicketAction(action: unknown, proposalId: string): Record<string, unknown> | null {
  if (!action || typeof action !== 'object') return null;
  const value = action as Record<string, unknown>; const payload = value.payload;
  if (value.action !== 'create_ticket' || !payload || typeof payload !== 'object') return null;
  const p = payload as Record<string, unknown>;
  if (typeof p.subject !== 'string' || typeof p.description !== 'string') return null;
  return { action: 'create_ticket', proposal_id: proposalId, payload: p };
}
export function normalizeToolLogs(input: unknown): Array<{ tool: string; status: string }> {
  if (!input || typeof input !== 'object') return [];
  const logs = (input as Record<string, unknown>).logs;
  if (!Array.isArray(logs)) return [];
  return logs.filter((e): e is {tool:string;status:string} => !!e && typeof e === 'object' && typeof (e as any).tool === 'string' && TOOLS.has((e as any).tool) && typeof (e as any).status === 'string' && STATUSES.has((e as any).status)).slice(0, 20);
}
