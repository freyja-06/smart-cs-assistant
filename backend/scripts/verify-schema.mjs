import 'reflect-metadata';
import { DataSource } from 'typeorm';
import {
  ENTITIES,
  User,
  Product,
  KnowledgeDocument,
  DocumentChunk,
  ChatConversation,
  ChatMessage,
  SupportTicket,
  TicketMessage,
  UserRole,
  ProductCategory,
  DocType,
  DocumentStatus,
  ConversationStatus,
  ChatSender,
  TicketStatus,
  TicketSender,
} from '../dist/entities/index.js';

let failedCount = 0;

function pass(message) {
  console.log(`PASS: ${message}`);
}

function fail(message, err) {
  failedCount++;
  console.error(`FAIL: ${message}${err ? ` - ${err}` : ''}`);
}

async function main() {
  const url = process.env.DATABASE_URL;
  if (!url) {
    fail('DATABASE_URL environment variable must be set');
    process.exit(1);
  }

  const ds = new DataSource({
    type: 'postgres',
    url,
    entities: ENTITIES,
    synchronize: true,
  });

  try {
    await ds.initialize();
    pass('TypeORM DataSource initialized with synchronize: true');

    // 1. Assert: extension vector installed
    const extRows = await ds.query(
      "SELECT extname FROM pg_extension WHERE extname = 'vector'"
    );
    if (extRows.length > 0 && extRows[0].extname === 'vector') {
      pass('pgvector extension is installed');
    } else {
      fail('pgvector extension is NOT installed');
    }

    // 2. Assert: exactly these 8 tables exist
    const expectedTables = [
      'chat_conversations',
      'chat_messages',
      'document_chunks',
      'knowledge_documents',
      'products',
      'support_tickets',
      'ticket_messages',
      'users',
    ].sort();

    const tableRows = await ds.query(
      "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
    );
    const actualTables = tableRows.map((r) => r.table_name).sort();
    const tablesMatch =
      actualTables.length === expectedTables.length &&
      actualTables.every((t, i) => t === expectedTables[i]);
    if (tablesMatch) {
      pass(`Exactly 8 expected tables exist: ${actualTables.join(', ')}`);
    } else {
      fail(
        `Tables do not match. Expected: ${expectedTables.join(', ')}. Actual: ${actualTables.join(', ')}`
      );
    }

    // 3. Assert: document_chunks.embedding has format_type = 'vector(768)' and is NOT NULL
    const embeddingRows = await ds.query(`
      SELECT
        format_type(a.atttypid, a.atttypmod) AS format_type,
        a.attnotnull AS not_null
      FROM pg_attribute a
      JOIN pg_class c ON a.attrelid = c.oid
      JOIN pg_namespace n ON c.relnamespace = n.oid
      WHERE n.nspname = 'public' AND c.relname = 'document_chunks' AND a.attname = 'embedding';
    `);
    if (
      embeddingRows.length > 0 &&
      embeddingRows[0].format_type === 'vector(768)' &&
      embeddingRows[0].not_null === true
    ) {
      pass("document_chunks.embedding has format_type = 'vector(768)' and is NOT NULL");
    } else {
      fail(
        `document_chunks.embedding check failed. Row: ${JSON.stringify(embeddingRows[0])}`
      );
    }

    // 4. Assert: metadata, citations are jsonb
    const jsonbRows = await ds.query(`
      SELECT table_name, column_name, data_type
      FROM information_schema.columns
      WHERE table_schema = 'public'
        AND ((table_name = 'document_chunks' AND column_name = 'metadata')
          OR (table_name = 'chat_messages' AND column_name = 'citations'))
      ORDER BY table_name, column_name;
    `);
    const metadataOk = jsonbRows.some(
      (r) => r.table_name === 'document_chunks' && r.column_name === 'metadata' && r.data_type === 'jsonb'
    );
    const citationsOk = jsonbRows.some(
      (r) => r.table_name === 'chat_messages' && r.column_name === 'citations' && r.data_type === 'jsonb'
    );
    if (metadataOk && citationsOk) {
      pass('document_chunks.metadata and chat_messages.citations are jsonb');
    } else {
      fail(`jsonb columns check failed: ${JSON.stringify(jsonbRows)}`);
    }

    // 5. Assert: FK delete rules
    const fkRows = await ds.query(`
      SELECT
        tc.table_name,
        kcu.column_name,
        rc.delete_rule
      FROM information_schema.table_constraints AS tc
      JOIN information_schema.key_column_usage AS kcu
        ON tc.constraint_name = kcu.constraint_name
      JOIN information_schema.referential_constraints AS rc
        ON tc.constraint_name = rc.constraint_name
      WHERE tc.constraint_type = 'FOREIGN KEY'
        AND tc.table_schema = 'public'
      ORDER BY tc.table_name, kcu.column_name;
    `);

    const expectedFkRules = [
      { table: 'knowledge_documents', column: 'product_id', expected: 'SET NULL' },
      { table: 'knowledge_documents', column: 'uploaded_by', expected: ['RESTRICT', 'NO ACTION'] },
      { table: 'document_chunks', column: 'document_id', expected: 'CASCADE' },
      { table: 'chat_conversations', column: 'user_id', expected: 'CASCADE' },
      { table: 'chat_conversations', column: 'product_id', expected: 'SET NULL' },
      { table: 'chat_messages', column: 'conversation_id', expected: 'CASCADE' },
      { table: 'support_tickets', column: 'conversation_id', expected: 'SET NULL' },
      { table: 'support_tickets', column: 'user_id', expected: 'CASCADE' },
      { table: 'support_tickets', column: 'product_id', expected: ['RESTRICT', 'NO ACTION'] },
      { table: 'ticket_messages', column: 'ticket_id', expected: 'CASCADE' },
    ];

    let allFkMatch = true;
    for (const rule of expectedFkRules) {
      const match = fkRows.find(
        (r) => r.table_name === rule.table && r.column_name === rule.column
      );
      if (!match) {
        allFkMatch = false;
        fail(`Missing FK constraint for ${rule.table}.${rule.column}`);
      } else {
        const allowed = Array.isArray(rule.expected) ? rule.expected : [rule.expected];
        if (!allowed.includes(match.delete_rule)) {
          allFkMatch = false;
          fail(
            `FK delete rule for ${rule.table}.${rule.column} is ${match.delete_rule}, expected ${allowed.join('/')}`
          );
        }
      }
    }
    if (allFkMatch) {
      pass('All 10 foreign key delete rules match expected specifications');
    }

    // Clear tables before behaviour checks
    await ds.query(
      'TRUNCATE users, products, knowledge_documents, document_chunks, chat_conversations, chat_messages, support_tickets, ticket_messages CASCADE'
    );

    const userRepo = ds.getRepository(User);
    const prodRepo = ds.getRepository(Product);
    const docRepo = ds.getRepository(KnowledgeDocument);
    const chunkRepo = ds.getRepository(DocumentChunk);
    const convRepo = ds.getRepository(ChatConversation);
    const chatMsgRepo = ds.getRepository(ChatMessage);
    const ticketRepo = ds.getRepository(SupportTicket);
    const ticketMsgRepo = ds.getRepository(TicketMessage);

    // Behaviour a: insert user, product, knowledge_document, 3 chunks with distinct 768-dim vectors and metadata.doc_type='manual'
    // Query ORDER BY embedding <=> $1::vector LIMIT 1 with chunk #2's vector -> returns chunk #2;
    // JSONB filter metadata->>'doc_type' = 'manual' returns 3 rows;
    const u1 = await userRepo.save({
      email: 'tester@example.com',
      passwordHash: 'secret_hash',
      role: UserRole.USER,
      fullName: 'Test User',
    });
    const p1 = await prodRepo.save({
      modelCode: 'MODEL-001',
      name: 'Washing Machine Deluxe',
      category: ProductCategory.WASHING_MACHINE,
      manufacturer: 'Acme',
    });
    const doc1 = await docRepo.save({
      productId: p1.id,
      docType: DocType.MANUAL,
      fileName: 'manual.pdf',
      filePath: '/docs/manual.pdf',
      status: DocumentStatus.COMPLETED,
      progress: 100,
      uploadedById: u1.id,
    });

    const v1 = Array(768).fill(0);
    v1[0] = 1.0;
    const v2 = Array(768).fill(0);
    v2[1] = 1.0;
    const v3 = Array(768).fill(0);
    v3[2] = 1.0;

    const chunk1 = await chunkRepo.save({
      documentId: doc1.id,
      content: 'Chunk 1 content',
      embedding: v1,
      metadata: { doc_type: 'manual', seq: 1 },
    });
    const chunk2 = await chunkRepo.save({
      documentId: doc1.id,
      content: 'Chunk 2 content',
      embedding: v2,
      metadata: { doc_type: 'manual', seq: 2 },
    });
    const chunk3 = await chunkRepo.save({
      documentId: doc1.id,
      content: 'Chunk 3 content',
      embedding: v3,
      metadata: { doc_type: 'manual', seq: 3 },
    });

    const simQuery = await ds.query(
      'SELECT id, content FROM document_chunks ORDER BY embedding <=> $1::vector LIMIT 1',
      ['[' + v2.join(',') + ']']
    );
    const simOk = simQuery.length === 1 && simQuery[0].id === chunk2.id;
    const jsonbQuery = await ds.query(
      "SELECT id FROM document_chunks WHERE metadata->>'doc_type' = 'manual'"
    );
    const jsonbOk = jsonbQuery.length === 3;

    if (simOk && jsonbOk) {
      pass(
        'Behaviour a: Vector similarity query matches chunk #2 and JSONB filter matches 3 rows'
      );
    } else {
      fail(
        `Behaviour a failed: simOk=${simOk} (got ${simQuery[0]?.id}, expected ${chunk2.id}), jsonbOk=${jsonbOk} (count=${jsonbQuery.length})`
      );
    }

    // Behaviour b: inserting a 767-dim vector fails
    let dimErrorThrown = false;
    try {
      const v767 = '[' + Array(767).fill(0).join(',') + ']';
      await ds.query(
        "INSERT INTO document_chunks (id, document_id, content, embedding) VALUES (gen_random_uuid(), $1, 'bad', $2::vector)",
        [doc1.id, v767]
      );
    } catch (err) {
      dimErrorThrown = err.message.includes('768') || err.message.includes('dimensions');
    }
    if (dimErrorThrown) {
      pass('Behaviour b: Inserting a 767-dim vector rejected by Postgres');
    } else {
      fail('Behaviour b: Inserting a 767-dim vector did not throw expected dimension error');
    }

    // Behaviour c: deleting the document removes its chunks (count 0)
    await docRepo.delete(doc1.id);
    const remainingChunks = await chunkRepo.count({ where: { documentId: doc1.id } });
    if (remainingChunks === 0) {
      pass('Behaviour c: Deleting document cascades and removes all chunks (count 0)');
    } else {
      fail(`Behaviour c: Expected 0 chunks after document delete, found ${remainingChunks}`);
    }

    // Behaviour d: create conversation -> message (citations default []) -> ticket (conversation_id set) -> ticket_message;
    // deleting the conversation sets ticket.conversation_id NULL and deletes chat_messages;
    // deleting the product while the ticket exists fails (RESTRICT);
    const conv1 = await convRepo.save({
      userId: u1.id,
      productId: p1.id,
      status: ConversationStatus.ACTIVE,
    });
    const msg1 = await chatMsgRepo.save({
      conversationId: conv1.id,
      sender: ChatSender.USER,
      content: 'Can you help me with error code E01?',
    });

    const msgInDb = await ds.query('SELECT citations FROM chat_messages WHERE id = $1', [
      msg1.id,
    ]);
    const citationsDefaultOk =
      Array.isArray(msgInDb[0]?.citations) && msgInDb[0].citations.length === 0;

    const ticket1 = await ticketRepo.save({
      conversationId: conv1.id,
      userId: u1.id,
      productId: p1.id,
      errorCode: 'E01',
      issueDescription: 'Washing machine does not drain',
      stepsAlreadyTried: 'Checked filter',
      status: TicketStatus.OPEN,
    });
    const tMsg1 = await ticketMsgRepo.save({
      ticketId: ticket1.id,
      sender: TicketSender.USER,
      content: 'Still waiting for an agent',
    });

    // Delete conversation
    await convRepo.delete(conv1.id);

    const reloadedTicket = await ticketRepo.findOneBy({ id: ticket1.id });
    const ticketConvNull = reloadedTicket !== null && reloadedTicket.conversationId === null;

    const remainingChatMsgs = await chatMsgRepo.count({
      where: { conversationId: conv1.id },
    });
    const chatMsgsDeleted = remainingChatMsgs === 0;

    let prodDeleteBlocked = false;
    try {
      await prodRepo.delete(p1.id);
    } catch (err) {
      prodDeleteBlocked =
        err.message.includes('violates foreign key constraint') ||
        err.message.includes('foreign key');
    }

    if (citationsDefaultOk && ticketConvNull && chatMsgsDeleted && prodDeleteBlocked) {
      pass(
        'Behaviour d: Conversation delete sets ticket.conversation_id NULL, cascades chat_messages; product delete blocked by ticket (RESTRICT)'
      );
    } else {
      fail(
        `Behaviour d failed: citationsDefaultOk=${citationsDefaultOk}, ticketConvNull=${ticketConvNull}, chatMsgsDeleted=${chatMsgsDeleted}, prodDeleteBlocked=${prodDeleteBlocked}`
      );
    }

    // Behaviour e: enum columns reject an invalid value (e.g. product category 'tv')
    let enumRejected = false;
    try {
      await ds.query(
        "INSERT INTO products (id, model_code, name, category) VALUES (gen_random_uuid(), 'TV-INVALID', 'Smart TV', 'tv')"
      );
    } catch (err) {
      enumRejected =
        err.message.includes('invalid input value for enum') ||
        err.message.includes('enum');
    }
    if (enumRejected) {
      pass("Behaviour e: Invalid enum value 'tv' rejected by Postgres");
    } else {
      fail("Behaviour e: Invalid enum value 'tv' was not rejected");
    }

    // Clean up tables at the end
    await ds.query(
      'TRUNCATE users, products, knowledge_documents, document_chunks, chat_conversations, chat_messages, support_tickets, ticket_messages CASCADE'
    );
    pass('Cleaned up test data from all tables');
  } catch (err) {
    fail('Unexpected exception during verification', err.stack || err.message);
  } finally {
    if (ds.isInitialized) {
      await ds.destroy();
    }
  }

  if (failedCount > 0) {
    console.error(`Verification completed with ${failedCount} failures.`);
    process.exit(1);
  } else {
    console.log('All verification checks PASSED successfully.');
  }
}

main().catch((err) => {
  console.error('Fatal error:', err);
  process.exit(1);
});
