import { describe, expect, it } from 'vitest';
import { ValidationPipe } from '@nestjs/common';
import { ConfirmTicketDto } from './confirm-ticket.dto.js';

describe('confirm ticket request contract', () => {
  const pipe = new ValidationPipe({ transform: true, whitelist: true, forbidNonWhitelisted: true });
  const metadata = { type: 'body' as const, metatype: ConfirmTicketDto };
  const valid = { proposal_id: 'a8ce1677-cc1b-4d97-a9a0-bcfac41137c1', subject: 'Help', description: 'Problem' };

  it('accepts a proposal without a product model', async () => {
    await expect(pipe.transform(valid, metadata)).resolves.toMatchObject(valid);
  });

  it.each(['conversation_id', 'mcp_tool_logs'])('rejects client supplied %s', async (field) => {
    await expect(pipe.transform({ ...valid, [field]: 'untrusted' }, metadata)).rejects.toThrow();
  });

  it('rejects a malformed proposal id', async () => {
    await expect(pipe.transform({ ...valid, proposal_id: 'bad' }, metadata)).rejects.toThrow();
  });
});
